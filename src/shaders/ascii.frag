#version 440

layout(location = 0) in vec2 qt_TexCoord0;
layout(location = 0) out vec4 fragColor;

layout(std140, binding = 0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    vec4 uScreenAndVideo;   // xy = screen px size, zw = video size
    vec4 uCellAndAtlas;     // xy = cell px size, z = glyphCount, w = edgeBoost
    vec4 uToneAndCrt;       // x = density, y = contrast, z = brightness, w = scanlineIntensity (<=0 disables)
    vec4 uColorAndQuality;  // x = gamma, y = fitMode (0=cover, 1=contain), z = qualityMode (0..3), w = unused
};

layout(binding = 1) uniform sampler2D uVideo;
layout(binding = 2) uniform sampler2D uAtlas;

void sampleTap(vec2 uv, inout vec3 sumRGB, inout float sumL, inout float minL, inout float maxL) {
    vec3 rgb = texture(uVideo, clamp(uv, vec2(0.001), vec2(0.999))).rgb;
    float l = dot(rgb, vec3(0.2126, 0.7152, 0.0722));
    sumRGB += rgb;
    sumL += l;
    minL = min(minL, l);
    maxL = max(maxL, l);
}

void main() {
    vec2 screenSize  = max(uScreenAndVideo.xy, vec2(1.0));
    vec2 videoSize   = max(uScreenAndVideo.zw, vec2(1.0));
    vec2 cellSize    = max(uCellAndAtlas.xy, vec2(2.0));
    float glyphCount = max(uCellAndAtlas.z, 2.0);
    float edgeBoost  = clamp(uCellAndAtlas.w, 0.0, 1.0);

    float density    = max(uToneAndCrt.x, 0.15);
    float contrast   = clamp(uToneAndCrt.y, 0.1, 4.0);
    float brightness = clamp(uToneAndCrt.z, -1.0, 1.0);
    float scanInt    = uToneAndCrt.w;

    float gamma      = clamp(uColorAndQuality.x, 0.25, 3.0);
    float fitMode    = uColorAndQuality.y;
    float qualMode   = uColorAndQuality.z;

    vec2 fragPx  = qt_TexCoord0 * screenSize;
    vec2 cellIdx = floor(fragPx / cellSize);
    vec2 localUV = fract(fragPx / cellSize);

    vec2 cellCenterPx = (cellIdx + 0.5) * cellSize;
    vec2 screenUV = cellCenterPx / screenSize;

    // Aspect-ratio mapping: Cover (0) crops excess to fill screen; Contain (1) fits whole video with pure black bars
    float screenAspect = screenSize.x / screenSize.y;
    float videoAspect  = videoSize.x / videoSize.y;
    vec2 uvScale = vec2(1.0);
    if (fitMode < 0.5) {
        if (screenAspect > videoAspect) {
            uvScale.y = videoAspect / screenAspect;
        } else {
            uvScale.x = screenAspect / videoAspect;
        }
    } else {
        if (screenAspect > videoAspect) {
            uvScale.x = screenAspect / videoAspect;
        } else {
            uvScale.y = videoAspect / screenAspect;
        }
    }
    // Raw mode: show the original video frame without ASCII processing.
    if (uColorAndQuality.w > 0.5) {
        vec2 rawUV = (qt_TexCoord0 - 0.5) * uvScale + 0.5;

        if (rawUV.x < 0.0 || rawUV.x > 1.0 ||
            rawUV.y < 0.0 || rawUV.y > 1.0) {
            fragColor = vec4(0.0, 0.0, 0.0, qt_Opacity);
            return;
        }

        vec3 rawRGB = texture(uVideo, clamp(rawUV, vec2(0.001), vec2(0.999))).rgb;
        fragColor = vec4(rawRGB * qt_Opacity, qt_Opacity);
        return;
    }

    vec2 videoUV = (screenUV - 0.5) * uvScale + 0.5;

    if (videoUV.x < 0.0 || videoUV.x > 1.0 || videoUV.y < 0.0 || videoUV.y > 1.0) {
        fragColor = vec4(0.0, 0.0, 0.0, qt_Opacity);
        return;
    }

    vec2 cellStep = (cellSize / screenSize) * uvScale * 0.32;
    vec3 sumRGB = vec3(0.0);
    float sumL = 0.0;
    float minL = 1.0;
    float maxL = 0.0;
    float taps = 1.0;

    if (qualMode < 0.5) {
        // Performance: 1-tap center sample
        sampleTap(videoUV, sumRGB, sumL, minL, maxL);
        taps = 1.0;
    } else if (qualMode < 1.5) {
        // Balanced: 5-tap cross sampling
        sampleTap(videoUV, sumRGB, sumL, minL, maxL);
        sampleTap(videoUV + vec2(-cellStep.x, 0.0), sumRGB, sumL, minL, maxL);
        sampleTap(videoUV + vec2( cellStep.x, 0.0), sumRGB, sumL, minL, maxL);
        sampleTap(videoUV + vec2(0.0, -cellStep.y), sumRGB, sumL, minL, maxL);
        sampleTap(videoUV + vec2(0.0,  cellStep.y), sumRGB, sumL, minL, maxL);
        taps = 5.0;
    } else {
        // High / Ultra: 9-tap 3x3 sub-cell sampling for crisp edge & color fidelity
        for (int dy = -1; dy <= 1; ++dy) {
            for (int dx = -1; dx <= 1; ++dx) {
                sampleTap(videoUV + vec2(float(dx), float(dy)) * cellStep, sumRGB, sumL, minL, maxL);
            }
        }
        taps = 9.0;
    }

    vec3 avgRGB = sumRGB / taps;
    float avgL = sumL / taps;
    float localRange = max(maxL - minL, 0.0);
    float inkWeight = clamp(localRange * 2.2, 0.0, 1.0) * edgeBoost;

    // Blend luminance slightly with max RGB channel so saturated blues/reds choose readable glyphs
    float maxChannel = max(avgRGB.r, max(avgRGB.g, avgRGB.b));
    float percepL = mix(avgL, maxChannel, 0.25);
    float lum = mix(percepL, minL, inkWeight);

    // Apply gamma, contrast, brightness
    float invGamma = 1.0 / gamma;
    lum = pow(max(lum, 0.0), invGamma);
    lum = clamp((lum - 0.5) * contrast + 0.5 + brightness, 0.0, 1.0);

    // Density shapes tonal fill & black cutoff
    float blackCutoff = mix(0.14, 0.015, clamp(density * 0.5, 0.0, 1.0));
    float adjusted = clamp((lum - blackCutoff) / max(1.0 - blackCutoff, 0.001), 0.0, 1.0);
    adjusted = pow(adjusted, 1.0 / density);

    float gIdx = floor(clamp(adjusted, 0.0, 0.9999) * glyphCount);
    if (gIdx <= 0.5) {
        fragColor = vec4(0.0, 0.0, 0.0, qt_Opacity);
        return;
    }

    float slotU = mix(0.06, 0.94, localUV.x);
    float slotV = mix(0.03, 0.97, localUV.y);
    vec2 atlasUV = vec2((gIdx + slotU) / glyphCount, slotV);
    float glyphAlpha = texture(uAtlas, atlasUV).a;
    if (glyphAlpha <= 0.001) {
        fragColor = vec4(0.0, 0.0, 0.0, qt_Opacity);
        return;
    }

    // Preserve exact original RGB video colors per cell
    vec3 rgbAdj = pow(max(avgRGB, vec3(0.0)), vec3(invGamma));
    rgbAdj = clamp((rgbAdj - 0.5) * contrast + 0.5 + brightness, 0.0, 1.0);
    float inkScale = (percepL > 0.001) ? clamp(mix(1.0, minL / percepL, inkWeight * 0.65), 0.2, 1.0) : 1.0;

    vec3 color = rgbAdj * inkScale * glyphAlpha;

    // Optional CRT scanlines
    if (scanInt > 0.001) {
        float scanWave = 0.5 + 0.5 * sin(fragPx.y * 3.14159265);
        color *= (1.0 - clamp(scanInt, 0.0, 0.85) * scanWave);
    }

    fragColor = vec4(color * qt_Opacity, qt_Opacity);
}

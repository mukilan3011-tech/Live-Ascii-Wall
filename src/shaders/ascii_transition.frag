#version 440

layout(location = 0) in vec2 qt_TexCoord0;
layout(location = 0) out vec4 fragColor;

layout(std140, binding = 0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    vec4 uParams;         // x = progress [0..1], y = effectId [0..23], z = seed, w = glyphCount
    vec4 uScreenAndCell;  // xy = screen px size, zw = cell px size
    vec4 uStyle;          // x = intensity [0.25..2.0], y = quality [0..2], z = reverse (0/1), w = backgroundFade [0..1]
    vec4 uVisualA;        // x = strength, y = edgeSoftness, z = noiseIntensity, w = distortion
    vec4 uVisualB;        // x = zoomIntensity, y = movementIntensity, z = colorBlend, w = particleDensity
    vec4 uVisualC;        // x = waveFrequency, yzw = reserved
};

layout(binding = 1) uniform sampler2D uOldAscii;
layout(binding = 2) uniform sampler2D uNewAscii;
layout(binding = 3) uniform sampler2D uAtlas;

float hash12(vec2 p) {
    vec3 p3 = fract(vec3(p.xyx) * 0.1031);
    p3 += dot(p3, p3.yzx + 33.33);
    return fract((p3.x + p3.y) * p3.z);
}

vec2 hash22(vec2 p) {
    vec3 p3 = fract(vec3(p.xyx) * vec3(0.1031, 0.1030, 0.0973));
    p3 += dot(p3, p3.yzx + 33.33);
    return fract((p3.xx + p3.yz) * p3.zy);
}

vec3 sampleGlyphTint(vec2 localUV, float glyphSeed, vec3 tintColor) {
    float gCount = max(uParams.w, 2.0);
    float gIdx = clamp(floor(fract(glyphSeed) * (gCount - 1.0)) + 1.0, 1.0, gCount - 1.0);
    float slotU = mix(0.06, 0.94, localUV.x);
    float slotV = mix(0.03, 0.97, localUV.y);
    float alpha = texture(uAtlas, vec2((gIdx + slotU) / gCount, slotV)).a;
    return tintColor * alpha;
}

void main() {
    float p = clamp(uParams.x, 0.0, 1.0);
    int effect = int(floor(uParams.y + 0.5));
    float seed = uParams.z;
    float intensity = clamp(uStyle.x > 0.01 ? uStyle.x : 1.0, 0.25, 2.0);
    float qual = clamp(uStyle.y, 0.0, 2.0);
    bool rev = uStyle.z > 0.5;
    float bgFade = clamp(uStyle.w, 0.0, 1.0);

    float strength = clamp(uVisualA.x > 0.01 ? uVisualA.x : 1.0, 0.25, 2.0);
    float edgeSoft = clamp(uVisualA.y, 0.0, 1.0);
    float noiseInt = clamp(uVisualA.z, 0.0, 2.0);
    float distort = clamp(uVisualA.w, 0.0, 2.0);
    float zoomInt = clamp(uVisualB.x, 0.0, 2.0);
    float moveInt = clamp(uVisualB.y, 0.0, 2.0);
    float colorBlend = clamp(uVisualB.z, 0.0, 1.0);
    float particleDens = clamp(uVisualB.w > 0.01 ? uVisualB.w : 1.0, 0.25, 2.0);
    float waveFreq = clamp(uVisualC.x > 0.01 ? uVisualC.x : 1.0, 0.25, 2.0);

    float effInt = clamp(intensity * strength, 0.25, 2.5);
    float dirSign = rev ? -1.0 : 1.0;

    vec2 uv = clamp(qt_TexCoord0, vec2(0.0005), vec2(0.9995));
    vec2 screenSize = max(uScreenAndCell.xy, vec2(1.0));
    vec2 cellSize = max(uScreenAndCell.zw, vec2(4.0));
    if (qual < 0.5) {
        cellSize *= 1.35;
    } else if (qual > 1.5) {
        cellSize = max(cellSize * 0.85, vec2(4.0));
    }
    vec2 fragPx = uv * screenSize;
    vec2 cellIdx = floor(fragPx / cellSize);
    vec2 localUV = fract(fragPx / cellSize);
    vec2 cellUV = (cellIdx + 0.5) * cellSize / screenSize;
    vec2 dirCellUV = rev ? (vec2(1.0) - cellUV) : cellUV;

    if (p <= 0.0001) {
        fragColor = vec4(texture(uOldAscii, uv).rgb * qt_Opacity, qt_Opacity);
        return;
    }
    if (p >= 0.9999) {
        fragColor = vec4(texture(uNewAscii, uv).rgb * qt_Opacity, qt_Opacity);
        return;
    }

    vec3 oldCol = texture(uOldAscii, uv).rgb;
    vec3 newCol = texture(uNewAscii, uv).rgb;
    vec3 outCol = newCol;
    float aspect = screenSize.x / screenSize.y;

    if (effect == 0) {
        // 0: Matrix Rain
        float colDelay = hash12(vec2(cellIdx.x, seed)) * 0.30 * max(0.3, noiseInt);
        float speed = 1.0 + hash12(vec2(cellIdx.x + 7.0, seed)) * 0.40 * moveInt;
        float headY = clamp((p - colDelay) * speed / 0.55, 0.0, 1.35);
        float trail = headY - dirCellUV.y;
        float band = 0.14 * clamp(effInt, 0.5, 1.8) * mix(0.6, 1.5, edgeSoft);
        if (trail < 0.0) {
            outCol = oldCol;
        } else if (trail < band) {
            float g = hash12(cellIdx + floor(p * 24.0) + seed);
            vec3 rainTint = mix(vec3(0.15, 0.95, 0.35), vec3(0.85, 1.0, 0.9), 1.0 - trail / band);
            vec3 tinted = max(newCol, sampleGlyphTint(localUV, g, rainTint));
            outCol = mix(newCol, tinted, colorBlend);
        } else {
            outCol = newCol;
        }
    } else if (effect == 1) {
        // 1: Digital Glitch
        float band = floor(cellIdx.y * 0.35 * particleDens);
        float rnd = hash12(vec2(band, floor(p * 18.0) + seed));
        float burst = sin(p * 3.14159265);
        float shift = (rnd - 0.5) * 0.14 * effInt * distort * burst * step(0.45, rnd) * dirSign;
        vec2 gUV = clamp(uv + vec2(shift, 0.0), vec2(0.001), vec2(0.999));
        float ca = 0.006 * effInt * distort * burst * colorBlend;
        vec3 sOld = vec3(
            texture(uOldAscii, clamp(gUV + vec2(ca, 0.0), vec2(0.001), vec2(0.999))).r,
            texture(uOldAscii, gUV).g,
            texture(uOldAscii, clamp(gUV - vec2(ca, 0.0), vec2(0.001), vec2(0.999))).b
        );
        vec3 sNew = vec3(
            texture(uNewAscii, clamp(gUV + vec2(ca, 0.0), vec2(0.001), vec2(0.999))).r,
            texture(uNewAscii, gUV).g,
            texture(uNewAscii, clamp(gUV - vec2(ca, 0.0), vec2(0.001), vec2(0.999))).b
        );
        float cut = step(hash12(vec2(band + 13.0, seed)), p * 1.15 - 0.05);
        outCol = mix(sOld, sNew, cut);
        if (burst > 0.25 && hash12(cellIdx + floor(p * 20.0)) > mix(0.98, 0.84, clamp(noiseInt * 0.5, 0.0, 1.0))) {
            outCol = max(outCol, sampleGlyphTint(localUV, rnd * 17.0, vec3(0.35, 0.85, 1.0)) * colorBlend);
        }
    } else if (effect == 2) {
        // 2: ASCII Pixel Dissolve
        vec2 pCell = floor(cellIdx * particleDens);
        float threshold = 0.08 + hash12(pCell + seed) * 0.84 * clamp(noiseInt, 0.2, 1.5);
        float feather = mix(0.02, 0.16, edgeSoft);
        float edge = smoothstep(threshold - feather, threshold + feather, p);
        outCol = mix(oldCol, newCol, edge);
    } else if (effect == 3) {
        // 3: Horizontal Scanline
        float dist = p * 1.12 - dirCellUV.y;
        float glowW = 0.06 * clamp(effInt, 0.5, 1.8) * mix(0.5, 1.7, edgeSoft);
        if (dist < 0.0) {
            outCol = oldCol;
        } else if (dist < glowW) {
            float g = hash12(cellIdx + floor(p * 30.0));
            vec3 glow = max(newCol, sampleGlyphTint(localUV, g, vec3(0.75, 0.95, 1.0)));
            outCol = mix(newCol, mix(newCol, glow, colorBlend), 1.0 - dist / glowW);
        } else {
            outCol = newCol;
        }
    } else if (effect == 4) {
        // 4: Vertical Scanline
        float dist = p * 1.12 - dirCellUV.x;
        float glowW = 0.06 * clamp(effInt, 0.5, 1.8) * mix(0.5, 1.7, edgeSoft);
        if (dist < 0.0) {
            outCol = oldCol;
        } else if (dist < glowW) {
            float g = hash12(cellIdx + floor(p * 30.0));
            vec3 glow = max(newCol, sampleGlyphTint(localUV, g, vec3(0.75, 0.95, 1.0)));
            outCol = mix(newCol, mix(newCol, glow, colorBlend), 1.0 - dist / glowW);
        } else {
            outCol = newCol;
        }
    } else if (effect == 5) {
        // 5: Wave
        float wave = 0.06 * distort * sin(dirCellUV.y * 16.0 * waveFreq + p * 10.0 * moveInt);
        float front = p * 1.24 - 0.12;
        float feather = mix(0.02, 0.12, edgeSoft);
        float mask = smoothstep(front - feather, front + feather, dirCellUV.x + wave);
        vec2 dispUV = clamp(uv + vec2(0.0, 0.025 * effInt * distort * sin(p * 3.14159265) * sin(uv.x * 20.0 * waveFreq + p * 8.0 * moveInt) * dirSign), vec2(0.001), vec2(0.999));
        outCol = mix(texture(uNewAscii, dispUV).rgb, texture(uOldAscii, dispUV).rgb, mask);
    } else if (effect == 6) {
        // 6: Radial Explosion
        vec2 dir = cellUV - vec2(0.5);
        float len = max(length(dir), 0.001);
        vec2 unitDir = dir / len;
        float burst = sin(p * 3.14159265);
        float jitter = (hash12(cellIdx + seed) - 0.5) * 0.25 * noiseInt;
        vec2 offset = unitDir * burst * (0.14 + jitter) * effInt * zoomInt * moveInt * dirSign;
        vec2 oldSample = clamp(uv - offset, vec2(0.001), vec2(0.999));
        vec2 newSample = clamp(uv + offset * (1.0 - p), vec2(0.001), vec2(0.999));
        outCol = mix(texture(uOldAscii, oldSample).rgb, texture(uNewAscii, newSample).rgb, smoothstep(0.25, 0.75, p));
    } else if (effect == 7) {
        // 7: Random Character Replacement
        float lockTime = 0.08 + hash12(cellIdx + seed) * 0.58 * clamp(noiseInt, 0.3, 1.5);
        if (p < lockTime * 0.45) {
            outCol = oldCol;
        } else if (p < lockTime + 0.28) {
            float tick = floor(p * 26.0 * moveInt);
            float g = hash12(cellIdx + tick + seed);
            vec3 refCol = mix(oldCol, newCol, 0.5);
            float lum = max(max(refCol.r, refCol.g), refCol.b);
            vec3 scrambleTint = max(refCol, vec3(0.25)) * max(0.35, lum * 1.4 * effInt) * mix(0.4, 1.0, colorBlend);
            outCol = sampleGlyphTint(localUV, g, scrambleTint);
        } else {
            outCol = newCol;
        }
    } else if (effect == 8) {
        // 8: Mosaic Reveal
        float blockScale = mix(6.0 * clamp(effInt / particleDens, 0.6, 2.2), 1.0, p);
        vec2 blockIdx = floor(cellIdx / max(1.0, floor(blockScale)));
        float threshold = 0.06 + hash12(blockIdx + seed) * 0.88 * clamp(noiseInt, 0.3, 1.4);
        float feather = mix(0.02, 0.14, edgeSoft);
        float mask = smoothstep(threshold - feather, threshold + feather, p);
        outCol = mix(oldCol, newCol, mask);
    } else if (effect == 9) {
        // 9: Particle Scatter
        vec2 pCell = floor(cellIdx * particleDens);
        vec2 rnd = hash22(pCell + seed) - 0.5;
        float burst = sin(p * 3.14159265);
        vec2 scatterUV = clamp(uv + rnd * 0.16 * effInt * moveInt * distort * burst, vec2(0.001), vec2(0.999));
        float mixT = smoothstep(mix(0.3, 0.1, edgeSoft), mix(0.7, 0.9, edgeSoft), p);
        outCol = mix(texture(uOldAscii, scatterUV).rgb, texture(uNewAscii, scatterUV).rgb, mixT);
    } else if (effect == 10) {
        // 10: Center-Out Reveal
        vec2 d = abs(cellUV - vec2(0.5)) * 2.0;
        float boxDist = max(d.x, d.y);
        float target = rev ? (1.0 - boxDist) : boxDist;
        float feather = mix(0.02, 0.14, edgeSoft);
        float edge = smoothstep(p * 1.12 - feather, p * 1.12, target);
        outCol = mix(newCol, oldCol, edge);
    } else if (effect == 11) {
        // 11: Circular Dissolve
        vec2 d = (cellUV - vec2(0.5)) * vec2(aspect, 1.0);
        float maxR = length(vec2(0.5 * aspect, 0.5));
        float rNorm = length(d) / max(maxR, 0.001);
        float target = rev ? (1.0 - rNorm) : rNorm;
        float noise = (hash12(cellIdx + seed) - 0.5) * 0.12 * noiseInt;
        float feather = mix(0.02, 0.14, edgeSoft);
        float edge = smoothstep(p * 1.24 - 0.06 - feather, p * 1.24 - 0.06, target + noise);
        outCol = mix(newCol, oldCol, edge);
    } else if (effect == 12) {
        // 12: Fade Through Black
        float mid = 0.5;
        float feather = mix(0.01, 0.10, edgeSoft);
        if (p < mid) {
            float k = 1.0 - smoothstep(0.0, mid - feather, p);
            outCol = oldCol * k;
        } else {
            float k = smoothstep(mid + feather, 1.0, p);
            outCol = newCol * k;
        }
    } else if (effect == 13) {
        // 13: Horizontal Wave
        float burst = sin(p * 3.14159265);
        float rowShear = sin(cellIdx.y * 0.55 * waveFreq + p * 14.0 * moveInt) * 0.055 * effInt * distort * burst * dirSign;
        vec2 sUV = clamp(uv + vec2(rowShear, 0.0), vec2(0.001), vec2(0.999));
        float front = p * 1.20 - 0.10;
        float waveEdge = dirCellUV.x + 0.07 * distort * sin(dirCellUV.y * 18.0 * waveFreq + p * 9.0);
        float feather = mix(0.02, 0.12, edgeSoft);
        float mask = smoothstep(front - feather, front + feather, waveEdge);
        outCol = mix(texture(uNewAscii, sUV).rgb, texture(uOldAscii, sUV).rgb, mask);
    } else if (effect == 14) {
        // 14: Vertical Wave
        float burst = sin(p * 3.14159265);
        float colShear = sin(cellIdx.x * 0.55 * waveFreq + p * 14.0 * moveInt) * 0.055 * effInt * distort * burst * dirSign;
        vec2 sUV = clamp(uv + vec2(0.0, colShear), vec2(0.001), vec2(0.999));
        float front = p * 1.20 - 0.10;
        float waveEdge = dirCellUV.y + 0.07 * distort * sin(dirCellUV.x * 18.0 * waveFreq + p * 9.0);
        float feather = mix(0.02, 0.12, edgeSoft);
        float mask = smoothstep(front - feather, front + feather, waveEdge);
        outCol = mix(texture(uNewAscii, sUV).rgb, texture(uOldAscii, sUV).rgb, mask);
    } else if (effect == 15) {
        // 15: Ripple
        vec2 d = (uv - vec2(0.5)) * vec2(aspect, 1.0);
        float dist = length(d);
        vec2 dir = dist > 0.0001 ? d / dist : vec2(0.0);
        float burst = sin(p * 3.14159265);
        float ring = sin(dist * 34.0 * waveFreq - p * 18.0 * moveInt * dirSign) * 0.03 * effInt * distort * burst;
        vec2 rUV = clamp(uv + dir * ring / vec2(aspect, 1.0), vec2(0.001), vec2(0.999));
        float maxR = length(vec2(0.5 * aspect, 0.5));
        float rNorm = dist / max(maxR, 0.001);
        float target = rev ? (1.0 - rNorm) : rNorm;
        float feather = mix(0.02, 0.14, edgeSoft);
        float reveal = smoothstep(p * 1.16 - feather, p * 1.16, target);
        outCol = mix(texture(uNewAscii, rUV).rgb, texture(uOldAscii, rUV).rgb, reveal);
    } else if (effect == 16) {
        // 16: Swirl
        vec2 d = (uv - vec2(0.5)) * vec2(aspect, 1.0);
        float r = length(d);
        float burst = sin(p * 3.14159265);
        float angle = (1.0 - smoothstep(0.0, 0.75, r)) * 4.2 * effInt * distort * burst * dirSign;
        float s = sin(angle);
        float c = cos(angle);
        vec2 rot = vec2(d.x * c - d.y * s, d.x * s + d.y * c) / vec2(aspect, 1.0) + vec2(0.5);
        vec2 sUV = clamp(rot, vec2(0.001), vec2(0.999));
        float mixT = smoothstep(mix(0.3, 0.1, edgeSoft), mix(0.7, 0.9, edgeSoft), p);
        outCol = mix(texture(uOldAscii, sUV).rgb, texture(uNewAscii, sUV).rgb, mixT);
    } else if (effect == 17) {
        // 17: Diagonal Scanline
        float diag = (dirCellUV.x + dirCellUV.y) * 0.5;
        float dist = p * 1.14 - diag;
        float glowW = 0.06 * clamp(effInt, 0.5, 1.8) * mix(0.5, 1.7, edgeSoft);
        if (dist < 0.0) {
            outCol = oldCol;
        } else if (dist < glowW) {
            float g = hash12(cellIdx + floor(p * 28.0));
            vec3 glow = max(newCol, sampleGlyphTint(localUV, g, vec3(0.45, 0.90, 1.0)));
            outCol = mix(newCol, mix(newCol, glow, colorBlend), 1.0 - dist / glowW);
        } else {
            outCol = newCol;
        }
    } else if (effect == 18) {
        // 18: Left-to-Right Reveal
        float edge = p * 1.08 - 0.04;
        float feather = mix(0.015, 0.10, edgeSoft);
        float mask = smoothstep(edge - feather, edge + feather, dirCellUV.x);
        float rim = smoothstep(0.05, 0.0, abs(dirCellUV.x - edge));
        vec3 base = mix(newCol, oldCol, mask);
        outCol = max(base, sampleGlyphTint(localUV, hash12(cellIdx + floor(p * 24.0)), vec3(0.35, 0.85, 1.0)) * rim * effInt * colorBlend);
    } else if (effect == 19) {
        // 19: Right-to-Left Reveal
        float edge = 1.04 - p * 1.08;
        float feather = mix(0.015, 0.10, edgeSoft);
        float mask = smoothstep(edge + feather, edge - feather, dirCellUV.x);
        float rim = smoothstep(0.05, 0.0, abs(dirCellUV.x - edge));
        vec3 base = mix(newCol, oldCol, mask);
        outCol = max(base, sampleGlyphTint(localUV, hash12(cellIdx + floor(p * 24.0)), vec3(0.35, 0.85, 1.0)) * rim * effInt * colorBlend);
    } else if (effect == 20) {
        // 20: Top-to-Bottom Reveal
        float edge = p * 1.08 - 0.04;
        float feather = mix(0.015, 0.10, edgeSoft);
        float mask = smoothstep(edge - feather, edge + feather, dirCellUV.y);
        float rim = smoothstep(0.05, 0.0, abs(dirCellUV.y - edge));
        vec3 base = mix(newCol, oldCol, mask);
        outCol = max(base, sampleGlyphTint(localUV, hash12(cellIdx + floor(p * 24.0)), vec3(0.35, 0.85, 1.0)) * rim * effInt * colorBlend);
    } else if (effect == 21) {
        // 21: Bottom-to-Top Reveal
        float edge = 1.04 - p * 1.08;
        float feather = mix(0.015, 0.10, edgeSoft);
        float mask = smoothstep(edge + feather, edge - feather, dirCellUV.y);
        float rim = smoothstep(0.05, 0.0, abs(dirCellUV.y - edge));
        vec3 base = mix(newCol, oldCol, mask);
        outCol = max(base, sampleGlyphTint(localUV, hash12(cellIdx + floor(p * 24.0)), vec3(0.35, 0.85, 1.0)) * rim * effInt * colorBlend);
    } else if (effect == 22) {
        // 22: Zoom Reveal
        float oldScale = rev ? max(0.4, 1.0 - p * 0.35 * zoomInt) : (1.0 + p * 0.55 * effInt * zoomInt);
        float newScale = rev ? mix(0.65, 1.0, p) : mix(1.35 * clamp(effInt * zoomInt, 0.8, 1.6), 1.0, p);
        vec2 oldZ = clamp((uv - vec2(0.5)) / oldScale + vec2(0.5), vec2(0.001), vec2(0.999));
        vec2 newZ = clamp((uv - vec2(0.5)) / newScale + vec2(0.5), vec2(0.001), vec2(0.999));
        outCol = mix(texture(uOldAscii, oldZ).rgb, texture(uNewAscii, newZ).rgb, smoothstep(0.15, 0.85, p));
    } else {
        // 23: Pixel Shatter
        vec2 shardIdx = floor(cellIdx / max(1.5, 3.5 - particleDens));
        vec2 rnd = hash22(shardIdx + seed);
        float trigger = 0.05 + rnd.x * 0.55;
        float fall = clamp((p - trigger) / 0.45, 0.0, 1.0);
        vec2 drift = vec2((rnd.y - 0.5) * 0.14 * noiseInt, fall * 0.28 * dirSign) * fall * effInt * moveInt;
        vec2 shardUV = clamp(uv - drift, vec2(0.001), vec2(0.999));
        vec3 fallingOld = texture(uOldAscii, shardUV).rgb * (1.0 - fall);
        outCol = mix(fallingOld, newCol, smoothstep(0.05, 0.65, fall));
    }

    if (bgFade > 0.001 && effect != 12) {
        outCol *= (1.0 - bgFade * 0.85 * sin(p * 3.14159265));
    }

    fragColor = vec4(outCol * qt_Opacity, qt_Opacity);
}

cmake_minimum_required(VERSION 3.22)
project(ascii_luffy_wallpaper VERSION 2.0.0 LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_AUTOMOC ON)

find_package(Qt6 6.5 REQUIRED COMPONENTS Core Gui Quick Qml DBus ShaderTools)
find_package(PkgConfig REQUIRED)
pkg_check_modules(LIBAV REQUIRED IMPORTED_TARGET libavformat libavcodec libavutil)

qt_policy(SET QTP0001 NEW)

set(QML_USER_INSTALL_DIR "$ENV{HOME}/.local/lib/qt6/qml" CACHE PATH "User-local QML module install path")
set(WALLPAPER_SHADER_INSTALL_DIR "${CMAKE_CURRENT_SOURCE_DIR}/../wallpaper/contents/shaders" CACHE PATH "Output directory for compiled .qsb shaders")

qt_add_qml_module(asciiluffyplugin
    URI org.ascii.luffy
    VERSION 1.0
    OUTPUT_DIRECTORY "${CMAKE_CURRENT_BINARY_DIR}/qml/org/ascii/luffy"
    SOURCES
        AsciiAtlas.h
        AsciiAtlas.cpp
        AsciiBridge.h
        AsciiBridge.cpp
)

set_target_properties(asciiluffypluginplugin PROPERTIES
    BUILD_RPATH "${CMAKE_CURRENT_BINARY_DIR}"
    INSTALL_RPATH "$ORIGIN"
)

target_link_libraries(asciiluffyplugin PRIVATE
    Qt6::Core
    Qt6::Gui
    Qt6::Quick
    Qt6::Qml
    Qt6::DBus
    PkgConfig::LIBAV
)

find_program(QT_QSB_EXECUTABLE qsb
    HINTS
        "${Qt6_DIR}/../../../bin"
        "/usr/lib/qt6/bin"
        "/usr/bin"
    REQUIRED
)

file(MAKE_DIRECTORY "${WALLPAPER_SHADER_INSTALL_DIR}")
set(COMPILED_FRAG_QSB "${WALLPAPER_SHADER_INSTALL_DIR}/ascii.frag.qsb")

add_custom_command(
    OUTPUT "${COMPILED_FRAG_QSB}"
    COMMAND "${QT_QSB_EXECUTABLE}"
        --glsl "100 es,120,150,330"
        --hlsl 50
        --msl 12
        -o "${COMPILED_FRAG_QSB}"
        "${CMAKE_CURRENT_SOURCE_DIR}/shaders/ascii.frag"
    DEPENDS "${CMAKE_CURRENT_SOURCE_DIR}/shaders/ascii.frag"
    COMMENT "Compiling GPU RGB ASCII fragment shader to ${COMPILED_FRAG_QSB}"
)

add_custom_target(compile_wallpaper_shaders ALL DEPENDS "${COMPILED_FRAG_QSB}")

add_executable(ascii-render-check
    render_check.cpp
    AsciiAtlas.h
    AsciiAtlas.cpp
)

target_link_libraries(ascii-render-check PRIVATE
    Qt6::Core
    Qt6::Gui
    Qt6::Qml
    PkgConfig::LIBAV
)

install(TARGETS asciiluffyplugin asciiluffypluginplugin
    LIBRARY DESTINATION "${QML_USER_INSTALL_DIR}/org/ascii/luffy"
)

install(FILES
    "${CMAKE_CURRENT_BINARY_DIR}/qml/org/ascii/luffy/qmldir"
    "${CMAKE_CURRENT_BINARY_DIR}/qml/org/ascii/luffy/asciiluffyplugin.qmltypes"
    DESTINATION "${QML_USER_INSTALL_DIR}/org/ascii/luffy"
)

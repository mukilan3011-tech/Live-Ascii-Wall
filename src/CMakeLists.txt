cmake_minimum_required(VERSION 3.22)
project(ascii_wallpaper VERSION 2.0.0 LANGUAGES CXX)

include(CTest)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_AUTOMOC ON)

find_package(Qt6 6.4 REQUIRED COMPONENTS Core Gui Quick Qml DBus ShaderTools)
find_package(PkgConfig REQUIRED)
pkg_check_modules(LIBAV REQUIRED IMPORTED_TARGET libavformat libavcodec libavutil)
pkg_check_modules(X11_DESKTOP QUIET IMPORTED_TARGET x11 xext)

if(COMMAND qt_policy)
    if(Qt6Core_VERSION VERSION_GREATER_EQUAL "6.5")
        qt_policy(SET QTP0001 NEW)
    endif()
    if(Qt6Core_VERSION VERSION_GREATER_EQUAL "6.8")
        qt_policy(SET QTP0004 NEW)
    endif()
endif()

set(QML_USER_INSTALL_DIR "$ENV{HOME}/.local/lib/qt6/qml" CACHE PATH "User-local QML module install path")
set(BIN_USER_INSTALL_DIR "$ENV{HOME}/.local/bin" CACHE PATH "User-local binary install path")
set(WALLPAPER_SHADER_INSTALL_DIR "${CMAKE_CURRENT_SOURCE_DIR}/../wallpaper/contents/shaders" CACHE PATH "Output directory for compiled .qsb shaders")

qt_add_qml_module(asciiwallpaperplugin
    URI org.ascii.wallpaper
    VERSION 1.0
    OUTPUT_DIRECTORY "${CMAKE_CURRENT_BINARY_DIR}/qml/org/ascii/wallpaper"
    SOURCES
        AsciiAtlas.h
        AsciiAtlas.cpp
        AsciiBridge.h
        AsciiBridge.cpp
        ConfigStore.h
        ConfigStore.cpp
        TransitionEngine.h
        TransitionEngine.cpp
    QML_FILES
        qml/AsciiSurface.qml
)

set_target_properties(asciiwallpaperpluginplugin PROPERTIES
    BUILD_RPATH "${CMAKE_CURRENT_BINARY_DIR}"
    INSTALL_RPATH "$ORIGIN"
)

target_link_libraries(asciiwallpaperplugin PRIVATE
    Qt6::Core
    Qt6::Gui
    Qt6::Quick
    Qt6::Qml
    Qt6::DBus
    PkgConfig::LIBAV
)

# Portable Qt Shader Baker (qsb) discovery across Arch, Fedora, Ubuntu, Debian, Mint
if(TARGET Qt6::qsb)
    set(QT_QSB_COMMAND "$<TARGET_FILE:Qt6::qsb>")
    message(STATUS "Using CMake Qt6::qsb target for shader compilation")
else()
    set(_qt_qsb_hints
        "${Qt6_DIR}/../../../bin"
        "${Qt6_DIR}/../../../libexec"
        "/usr/lib/qt6/bin"
        "/usr/lib/qt6/libexec"
        "/usr/lib64/qt6/bin"
        "/usr/lib64/qt6/libexec"
        "/usr/lib/x86_64-linux-gnu/qt6/bin"
        "/usr/lib/x86_64-linux-gnu/qt6/libexec"
        "/usr/lib/aarch64-linux-gnu/qt6/bin"
        "/usr/bin"
    )
    find_program(QTPATHS6_EXECUTABLE NAMES qtpaths6 qtpaths)
    if(QTPATHS6_EXECUTABLE)
        execute_process(
            COMMAND "${QTPATHS6_EXECUTABLE}" --query QT_HOST_BINS
            OUTPUT_VARIABLE _qt_host_bins
            OUTPUT_STRIP_TRAILING_WHITESPACE
            ERROR_QUIET
        )
        execute_process(
            COMMAND "${QTPATHS6_EXECUTABLE}" --query QT_HOST_LIBEXECS
            OUTPUT_VARIABLE _qt_host_libexecs
            OUTPUT_STRIP_TRAILING_WHITESPACE
            ERROR_QUIET
        )
        list(PREPEND _qt_qsb_hints "${_qt_host_bins}" "${_qt_host_libexecs}")
    endif()
    find_program(QT_QSB_EXECUTABLE NAMES qsb qsb-qt6 HINTS ${_qt_qsb_hints} REQUIRED)
    set(QT_QSB_COMMAND "${QT_QSB_EXECUTABLE}")
    message(STATUS "Using discovered qsb executable: ${QT_QSB_COMMAND}")
endif()

# Embed compiled shader inside the org.ascii.wallpaper QML module for AsciiSurface.qml
qt_add_shaders(asciiwallpaperplugin "ascii_module_shaders"
    BATCHABLE
    PRECOMPILE
    OPTIMIZED
    PREFIX "/qt/qml/org/ascii/wallpaper"
    FILES
        "shaders/ascii.frag"
        "shaders/ascii_transition.frag"
)

# Also compile standalone .qsb into wallpaper/contents/shaders/ for ControlPanel preview & packaging
file(MAKE_DIRECTORY "${WALLPAPER_SHADER_INSTALL_DIR}")
set(COMPILED_FRAG_QSB "${WALLPAPER_SHADER_INSTALL_DIR}/ascii.frag.qsb")

add_custom_command(
    OUTPUT "${COMPILED_FRAG_QSB}"
    COMMAND "${QT_QSB_COMMAND}"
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

set(CMAKE_AUTORCC ON)

add_executable(ascii-wallpaper-host
    host/main.cpp
    host/host.qrc
    AsciiAtlas.h
    AsciiAtlas.cpp
    ConfigStore.h
    ConfigStore.cpp
)

add_dependencies(ascii-wallpaper-host asciiwallpaperplugin asciiwallpaperpluginplugin)

target_include_directories(ascii-wallpaper-host PRIVATE
    "${CMAKE_CURRENT_SOURCE_DIR}"
)

target_link_libraries(ascii-wallpaper-host PRIVATE
    Qt6::Core
    Qt6::Gui
    Qt6::Quick
    Qt6::Qml
    Qt6::DBus
    PkgConfig::LIBAV
)

if(TARGET PkgConfig::X11_DESKTOP)
    message(STATUS "X11/Xext found — enabling X11 desktop backend in ascii-wallpaper-host")
    target_link_libraries(ascii-wallpaper-host PRIVATE PkgConfig::X11_DESKTOP)
    target_compile_definitions(ascii-wallpaper-host PRIVATE ASCII_HAVE_X11_DESKTOP=1)
else()
    message(STATUS "X11/Xext not found — ascii-wallpaper-host will build without x11-desktop backend")
endif()

add_executable(ascii-dbus-test
    host/dbus_test.cpp
    AsciiBridge.h
    AsciiBridge.cpp
    ConfigStore.h
    ConfigStore.cpp
)

target_include_directories(ascii-dbus-test PRIVATE
    "${CMAKE_CURRENT_SOURCE_DIR}"
)

target_link_libraries(ascii-dbus-test PRIVATE
    Qt6::Core
    Qt6::Qml
    Qt6::DBus
)

add_executable(ascii-monitor-test
    host/monitor_test.cpp
    host/PrimarySurfaceCoordinator.h
)

target_include_directories(ascii-monitor-test PRIVATE
    "${CMAKE_CURRENT_SOURCE_DIR}/host"
)

target_link_libraries(ascii-monitor-test PRIVATE
    Qt6::Core
)

add_executable(ascii-live-switch-test
    host/live_switch_test.cpp
    AsciiAtlas.h
    AsciiAtlas.cpp
    ConfigStore.h
    ConfigStore.cpp
)

target_include_directories(ascii-live-switch-test PRIVATE
    "${CMAKE_CURRENT_SOURCE_DIR}"
)

target_compile_definitions(ascii-live-switch-test PRIVATE
    ASCII_SOURCE_ROOT="${CMAKE_CURRENT_SOURCE_DIR}/.."
)

target_link_libraries(ascii-live-switch-test PRIVATE
    Qt6::Core
    Qt6::Gui
    Qt6::Quick
    Qt6::Qml
    Qt6::DBus
    PkgConfig::LIBAV
)

add_executable(ascii-transition-test
    host/transition_test.cpp
    ConfigStore.h
    ConfigStore.cpp
    TransitionEngine.h
    TransitionEngine.cpp
)

target_include_directories(ascii-transition-test PRIVATE
    "${CMAKE_CURRENT_SOURCE_DIR}"
)

target_link_libraries(ascii-transition-test PRIVATE
    Qt6::Core
    Qt6::Qml
)

if(BUILD_TESTING)
    find_program(DBUS_RUN_SESSION_BIN dbus-run-session)
    add_test(NAME primary_surface_coordinator COMMAND ascii-monitor-test)
    if(DBUS_RUN_SESSION_BIN)
        add_test(NAME live_video_switch COMMAND "${DBUS_RUN_SESSION_BIN}" -- $<TARGET_FILE:ascii-live-switch-test>)
    else()
        add_test(NAME live_video_switch COMMAND ascii-live-switch-test)
    endif()
    add_test(NAME transition_engine COMMAND ascii-transition-test)
endif()

install(TARGETS asciiwallpaperplugin asciiwallpaperpluginplugin
    LIBRARY DESTINATION "${QML_USER_INSTALL_DIR}/org/ascii/wallpaper"
)

install(TARGETS ascii-wallpaper-host
    RUNTIME DESTINATION "${BIN_USER_INSTALL_DIR}"
)

install(FILES
    "${CMAKE_CURRENT_BINARY_DIR}/qml/org/ascii/wallpaper/qmldir"
    "${CMAKE_CURRENT_BINARY_DIR}/qml/org/ascii/wallpaper/asciiwallpaperplugin.qmltypes"
    DESTINATION "${QML_USER_INSTALL_DIR}/org/ascii/wallpaper"
)

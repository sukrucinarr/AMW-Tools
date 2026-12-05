cmake_minimum_required(VERSION 3.20)
project(HookDll LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_WINDOWS_EXPORT_ALL_SYMBOLS OFF)

# x64 only — matches Launcher (net8.0 x64)
if(NOT CMAKE_SIZEOF_VOID_P EQUAL 8)
    message(FATAL_ERROR "HookDll must be built as x64 to match the Launcher.")
endif()

# Output to the Launcher's runtime output directory so AppContext.BaseDirectory
# resolves the DLL at runtime (Launcher/MainWindow.xaml.cs looks for
# <exeDir>/HookDll/Release/HookDll.dll). We emit to BOTH the legacy shared
# folder (bin/HookDll) and the actual runtime dir so `dotnet run` and published
# builds both find it.
set(OUTPUT_DIR        "${CMAKE_SOURCE_DIR}/../Launcher/bin/HookDll")
set(RUNTIME_OUTPUT    "${CMAKE_SOURCE_DIR}/../Launcher/bin/Debug/net8.0-windows/win-x64/HookDll")

# Sources (added incrementally per phase)
add_library(${PROJECT_NAME} SHARED
    src/dllmain.cpp
    src/logger.cpp
    src/ipc_client.cpp
    src/d3d11_hook.cpp
    src/shader_cache.cpp
    src/shader_modifier.cpp
    src/tweak_applier.cpp
    src/iat_hook.cpp
    src/opengl_hook.cpp
    src/vulkan_hook.cpp
    src/glsl_classify.cpp
)

# Primary output goes to the Launcher runtime dir (where AppContext.BaseDirectory points).
# Multi-config generators (VS) use RUNTIME_OUTPUT_DIRECTORY_<CONFIG>.
set_target_properties(${PROJECT_NAME} PROPERTIES
    RUNTIME_OUTPUT_DIRECTORY_DEBUG   "${RUNTIME_OUTPUT}/Debug"
    RUNTIME_OUTPUT_DIRECTORY_RELEASE "${RUNTIME_OUTPUT}/Release"
)

# Also copy to the legacy shared folder for convenience / published builds.
add_custom_command(TARGET ${PROJECT_NAME} POST_BUILD
    COMMAND ${CMAKE_COMMAND} -E make_directory "${OUTPUT_DIR}/$<CONFIG>"
    COMMAND ${CMAKE_COMMAND} -E copy_if_different
        "$<TARGET_FILE:${PROJECT_NAME}>"
        "${OUTPUT_DIR}/$<CONFIG>/$<TARGET_FILE_NAME:${PROJECT_NAME}>"
)

target_include_directories(${PROJECT_NAME} PRIVATE include)

# Link Windows libs needed for hooks (added incrementally)
target_link_libraries(${PROJECT_NAME} PRIVATE
    dxgi
    d3d11
    d3d12
    d3dcompiler
    opengl32
    gdi32
    user32
    shell32
    kernel32
)

# Strip "lib" prefix on Windows
set_target_properties(${PROJECT_NAME} PROPERTIES PREFIX "")

# Unit test for the pure GLSL classifier (no GPU needed). TDD Task 7.
add_executable(glsl_classify_tests tests/test_glsl_classify.cpp src/glsl_classify.cpp)
target_include_directories(glsl_classify_tests PRIVATE include)
set_target_properties(glsl_classify_tests PROPERTIES PREFIX "")

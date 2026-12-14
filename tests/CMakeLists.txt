cmake_minimum_required(VERSION 3.24)
project(SSATGoCpuChecks LANGUAGES CXX)
set(CMAKE_CXX_STANDARD 20)
add_executable(go_cpu_tests go_cpu_tests.cpp
    ../src/lightfield_framebuffer.cpp ../src/ssat/phase1/phase_mapping.cpp
    ../src/render_scene_transform.cpp ../src/file_hash.cpp ../src/studio/capture.cpp)
target_include_directories(go_cpu_tests PRIVATE ../src)
target_compile_options(go_cpu_tests PRIVATE /fp:strict)
target_compile_definitions(go_cpu_tests PRIVATE NOMINMAX)
target_link_libraries(go_cpu_tests PRIVATE windowscodecs ole32 bcrypt)
enable_testing()
add_test(NAME go_cpu_tests COMMAND go_cpu_tests
    "${CMAKE_CURRENT_SOURCE_DIR}/../assets/falcor_go/CornellGo.json" "${CMAKE_CURRENT_BINARY_DIR}/evidence")

add_executable(display_profile_tests display_profile_tests.cpp
    ../src/lightfield_framebuffer.cpp ../src/ssat/phase1/phase_mapping.cpp
    ../src/render_scene_transform.cpp ../src/file_hash.cpp)
target_include_directories(display_profile_tests PRIVATE ../src)
target_compile_options(display_profile_tests PRIVATE /fp:strict)
target_compile_definitions(display_profile_tests PRIVATE NOMINMAX)
target_link_libraries(display_profile_tests PRIVATE bcrypt)
set(SSAT_TEST_RUNTIME "" CACHE PATH "Built Studio runtime with bundled scene assets")
if(SSAT_TEST_RUNTIME)
    add_test(NAME display_profile_tests COMMAND display_profile_tests
        "${SSAT_TEST_RUNTIME}" "${CMAKE_CURRENT_BINARY_DIR}/profile-evidence")
endif()

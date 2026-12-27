cmake_minimum_required(VERSION 3.16)
project(gclu_benchmarks VERSION 0.3.0 LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

if(NOT TARGET gclu_core_static)
    add_subdirectory(${CMAKE_CURRENT_SOURCE_DIR}/../modules/core ${CMAKE_CURRENT_BINARY_DIR}/gclu_core_build)
endif()

add_executable(bench_gclu_core src/bench_core.cpp)
target_link_libraries(bench_gclu_core PRIVATE gclu_core_static)
target_compile_definitions(bench_gclu_core PRIVATE GCLU_EXAMPLES_DIR="${CMAKE_CURRENT_SOURCE_DIR}/../modules/examples")

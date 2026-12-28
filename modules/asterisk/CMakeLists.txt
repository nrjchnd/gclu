cmake_minimum_required(VERSION 3.16)
project(asterisk_gclu VERSION 0.3.0 LANGUAGES C CXX)

set(CMAKE_C_STANDARD 11)
set(CMAKE_C_STANDARD_REQUIRED ON)

if(NOT TARGET gclu_core_static)
    add_subdirectory(${CMAKE_CURRENT_SOURCE_DIR}/../core ${CMAKE_CURRENT_BINARY_DIR}/gclu_core_build)
endif()

find_package(CURL REQUIRED)

add_library(asterisk_gclu_adapter STATIC
    src/res_gclu.c
    src/app_gclu.c
    src/http_action.c
    src/stasis_gclu.c
)
target_include_directories(asterisk_gclu_adapter PUBLIC ${CMAKE_CURRENT_SOURCE_DIR}/include)
target_link_libraries(asterisk_gclu_adapter PUBLIC gclu_core_static CURL::libcurl)

add_library(asterisk_gclu_shared SHARED
    src/res_gclu.c
    src/app_gclu.c
    src/http_action.c
    src/stasis_gclu.c
)
target_include_directories(asterisk_gclu_shared PUBLIC ${CMAKE_CURRENT_SOURCE_DIR}/include)
target_link_libraries(asterisk_gclu_shared PUBLIC gclu_core CURL::libcurl)

enable_testing()
add_executable(test_asterisk_gclu tests/test_asterisk_gclu.c)
target_link_libraries(test_asterisk_gclu PRIVATE asterisk_gclu_adapter)
target_compile_definitions(test_asterisk_gclu PRIVATE GCLU_EXAMPLES_DIR="${CMAKE_CURRENT_SOURCE_DIR}/../examples")
add_test(NAME asterisk_gclu_e2e COMMAND test_asterisk_gclu)

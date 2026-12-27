cmake_minimum_required(VERSION 3.16)
project(gclu_core VERSION 0.3.0 LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

set(GCLU_SOURCES
    src/sha256.cpp
    src/json.cpp
    src/engine.cpp
    src/resolver.cpp
)

add_library(gclu_core_static STATIC ${GCLU_SOURCES})
target_include_directories(gclu_core_static PUBLIC ${CMAKE_CURRENT_SOURCE_DIR}/include PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/src)

add_library(gclu_core SHARED ${GCLU_SOURCES})
target_include_directories(gclu_core PUBLIC ${CMAKE_CURRENT_SOURCE_DIR}/include PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/src)
target_compile_definitions(gclu_core PRIVATE GCLU_SHARED GCLU_EXPORTS)

if(MSVC)
    target_compile_options(gclu_core_static PRIVATE /W4 /EHsc)
    target_compile_options(gclu_core PRIVATE /W4 /EHsc)
    target_link_libraries(gclu_core_static PUBLIC ws2_32)
    target_link_libraries(gclu_core PRIVATE ws2_32)
elseif(WIN32)
    target_link_libraries(gclu_core_static PUBLIC ws2_32)
    target_link_libraries(gclu_core PRIVATE ws2_32)
else()
    target_compile_options(gclu_core_static PRIVATE -Wall -Wextra -Wpedantic)
    target_compile_options(gclu_core PRIVATE -Wall -Wextra -Wpedantic)
endif()

include(CTest)
if(BUILD_TESTING)
    add_executable(test_gclu_json tests/test_json.cpp src/json.cpp)
    target_include_directories(test_gclu_json PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/src)
    add_test(NAME gclu_json_parser_tests COMMAND test_gclu_json)

    add_executable(test_gclu_core tests/test_core.cpp)
    target_link_libraries(test_gclu_core PRIVATE gclu_core_static)
    target_include_directories(test_gclu_core PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/src
        ${CMAKE_CURRENT_SOURCE_DIR}/tests
    )
    target_compile_definitions(test_gclu_core PRIVATE GCLU_EXAMPLES_DIR="${CMAKE_CURRENT_SOURCE_DIR}/../examples")
    add_test(NAME gclu_core_unit_tests COMMAND test_gclu_core)

    add_executable(test_gclu_check_failure tests/check_failure.cpp)
    target_include_directories(test_gclu_check_failure PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/tests)
    add_test(NAME gclu_check_failure_probe COMMAND test_gclu_check_failure)
    set_tests_properties(gclu_check_failure_probe PROPERTIES WILL_FAIL TRUE)
endif()

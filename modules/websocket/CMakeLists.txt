cmake_minimum_required(VERSION 3.16)
project(gclu_ws_gateway VERSION 0.3.0 LANGUAGES C CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

if(NOT TARGET gclu_core_static)
    add_subdirectory(${CMAKE_CURRENT_SOURCE_DIR}/../core ${CMAKE_CURRENT_BINARY_DIR}/gclu_core_build)
endif()

find_package(OpenSSL REQUIRED)
find_package(ZLIB REQUIRED)
find_package(CURL REQUIRED)
find_package(Threads REQUIRED)

set(UWS_DIR "/opt/uWebSockets" CACHE PATH "Path to uWebSockets")

add_executable(gclu_ws_gateway
    src/ws_gclu_gateway.cpp
)
target_include_directories(gclu_ws_gateway PRIVATE
    ${CMAKE_CURRENT_SOURCE_DIR}/../core/include
    ${UWS_DIR}/src
    ${UWS_DIR}/uSockets/src
)
target_link_libraries(gclu_ws_gateway PRIVATE
    gclu_core_static
    ${UWS_DIR}/uSockets/uSockets.a
    OpenSSL::SSL
    OpenSSL::Crypto
    ZLIB::ZLIB
    CURL::libcurl
    Threads::Threads
)

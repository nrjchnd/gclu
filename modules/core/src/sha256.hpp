#ifndef GCLU_SHA256_HPP
#define GCLU_SHA256_HPP

#include <cstddef>
#include <cstdint>
#include <string>

namespace gclu {

std::string sha256_hex(const uint8_t *data, size_t len);
std::string sha256_hex(const std::string &data);

} // namespace gclu

#endif

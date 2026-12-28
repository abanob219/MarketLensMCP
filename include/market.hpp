#pragma once
#include <array>
#include <string>
#include <vector>
namespace ml {
struct Observation { std::string date; double close; };
using Series = std::vector<Observation>;
Series load_csv(const std::string& file);
std::string json_string(const std::string& text);
std::string info(const Series& s, const std::string& label);
std::string correlation(const Series& a, const Series& b, const std::string& a_label, const std::string& b_label);
std::string forecast(const Series& s, const std::string& label, unsigned train=60, double lambda=0.1);
std::string stress(const Series& s, const std::string& label, double shock, unsigned horizon=10);
}

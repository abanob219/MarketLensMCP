CXX ?= c++
CXXFLAGS ?= -std=c++17 -O2 -Wall -Wextra -Wpedantic
BIN := build/marketlens
.PHONY: all test demo clean
all: $(BIN)
$(BIN): src/main.cpp src/market.cpp include/market.hpp
	mkdir -p build
	$(CXX) $(CXXFLAGS) -Iinclude src/main.cpp src/market.cpp -o $(BIN)
test: all
	python3 -m unittest discover -s tests -v
demo: all
	python3 tools/build_report.py
clean:
	rm -rf build

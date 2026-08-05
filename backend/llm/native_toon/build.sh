#!/bin/bash
set -e
DIR="$(cd "$(dirname "$0")" && pwd)"
g++ -O3 -std=c++20 -fPIC -shared -fvisibility=hidden -flto -funroll-loops -fno-exceptions "$DIR/native_toon.cpp" -o "$DIR/native_toon.so"
echo "Successfully built optimized C++20 TOON binary: $DIR/native_toon.so"

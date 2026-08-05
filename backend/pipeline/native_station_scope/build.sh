#!/bin/bash
set -e
DIR="$(cd "$(dirname "$0")" && pwd)"
g++ -O3 -std=c++20 -fPIC -shared -fvisibility=hidden -flto "$DIR/native_station_scope.cpp" -o "$DIR/native_station_scope.so"
echo "Successfully built optimized C++20 binary: $DIR/native_station_scope.so"

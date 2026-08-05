#!/bin/bash
set -e
DIR="$(cd "$(dirname "$0")" && pwd)"
g++ -O3 -std=c++20 -fPIC -shared -fvisibility=hidden -flto -funroll-loops -fno-exceptions "$DIR/native_speech_normalizer.cpp" -o "$DIR/native_speech_normalizer.so"
echo "Successfully built optimized C++20 speech normalizer binary: $DIR/native_speech_normalizer.so"

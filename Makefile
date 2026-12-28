CXX ?= c++
CXXFLAGS ?= -O3 -DNDEBUG
PYTHON ?= python3

.PHONY: all play test clean
all: native/misho.so

native/misho.so: native/search.cpp native/evaluate.hpp native/chess.hpp
	$(CXX) $(CXXFLAGS) -std=c++17 -fPIC -shared native/search.cpp -o $@.tmp
	mv $@.tmp $@

play: all
	$(PYTHON) main.py

test: all
	$(PYTHON) -c "import native_backend as n; assert n.available"
	$(PYTHON) -m unittest discover -s tests -v

clean:
	rm -f native/misho.so native/misho.so.tmp

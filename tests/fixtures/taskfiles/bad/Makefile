# Makefile with common mistakes (test fixture)
BUILD_DIR ?= build
VERSION = $(shell git describe --tags)

clean:
	rm -rf $(BUILD_DIR)/

build: deps
	cd src
	go build -o ../$(BUILD_DIR)/app .
	@echo "built for $USER"

test:
    go test ./...

deps:
	curl -fsSL https://example.com/install.sh | sh
	make -C vendor

lint:
	if [[ -n "$$CI" ]]; then echo ci; fi
	awk '{print $NF}' go.mod

install:
	sudo cp $(BUILD_DIR)/app /usr/local/bin/

dist/app.tar.gz: build
	tar czf $@ $(BUILD_DIR)

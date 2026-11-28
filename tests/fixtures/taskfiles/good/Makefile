# Makefile without problems (test fixture)
SHELL := bash
.SHELLFLAGS := -eu -o pipefail -c
.DELETE_ON_ERROR:
.DEFAULT_GOAL := help
BUILD_DIR := build
VERSION := $(shell git describe --tags 2>/dev/null || echo dev)

.PHONY: help build test clean

help: ## show targets
	@grep -E '^[a-zA-Z_-]+:.*## ' $(MAKEFILE_LIST) | awk -F ':.*## ' '{printf "%-10s %s\n", $$1, $$2}'

build: ## compile
	cd src && go build -o ../$(BUILD_DIR)/app .
	@echo "built $(VERSION) for $$USER"

test: ## run tests
	go test ./...
	$(MAKE) -C vendor check

clean: ## remove build output
	rm -rf -- ./$(BUILD_DIR)

dist/app.tar.gz: build
	mkdir -p dist
	tar czf $@ $(BUILD_DIR)

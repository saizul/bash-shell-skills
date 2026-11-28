# Starter Makefile for project tasks (GNU make 3.81+).
# Replace the example commands; keep the header and the guards.

SHELL := bash
.SHELLFLAGS := -eu -o pipefail -c
.DELETE_ON_ERROR:
.DEFAULT_GOAL := help
MAKEFLAGS += --warn-undefined-variables --no-builtin-rules

BUILD_DIR := build
VERSION := $(shell git describe --tags --always 2>/dev/null || echo dev)

.PHONY: help build test lint fmt clean

help: ## show this help
	@grep -E '^[a-zA-Z0-9_-]+:.*## ' $(MAKEFILE_LIST) | \
	  awk -F ':.*## ' '{printf "  %-12s %s\n", $$1, $$2}'

build: ## build into the build folder
	mkdir -p -- "$(BUILD_DIR)"
	@echo "building $(VERSION)"
	# go build -o "$(BUILD_DIR)/app" ./cmd/app

test: ## run the tests
	@echo "run tests here, e.g. go test ./... or pytest"

lint: ## run linters
	@echo "run linters here"

fmt: ## format the code
	@echo "run formatters here"

clean: ## remove build output
	$(if $(strip $(BUILD_DIR)),,$(error BUILD_DIR is empty))
	rm -rf -- "./$(BUILD_DIR)"

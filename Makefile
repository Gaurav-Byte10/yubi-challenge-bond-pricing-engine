PYTHON := $(shell if [ -x .venv/bin/python ]; then echo .venv/bin/python; elif command -v python3.11 >/dev/null 2>&1; then echo python3.11; elif [ -x /opt/homebrew/bin/python3.11 ]; then echo /opt/homebrew/bin/python3.11; else echo python3; fi)

.PHONY: install test run docker-build docker-run clean

install:
	$(PYTHON) -m venv .venv
	.venv/bin/pip install --upgrade pip
	.venv/bin/pip install -r requirements.txt

test:
	$(PYTHON) -m pytest -v

run:
	$(PYTHON) -m pytest -q
	$(PYTHON) -m src.cli run-all --count 500 --seed 42

docker-build:
	docker build -t yubi-bond-pricing-engine .

docker-run: docker-build
	docker run --rm yubi-bond-pricing-engine

clean:
	rm -rf .pytest_cache __pycache__ src/__pycache__ tests/__pycache__ .venv

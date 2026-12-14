PYTHON ?= python3
PORT ?= 8502
export PYTHONPATH := $(CURDIR)/src
PY = $(if $(filter Windows_NT,$(OS)),.venv/Scripts/python.exe,.venv/bin/python)
.PHONY: review setup check test ui
setup:
	$(PYTHON) -m venv .venv
	$(PY) -m pip install -q -e ".[dev,history,ui]"
check:
	$(PY) -m cpigraph.pipeline.verify_release
	$(PY) -m pytest -q tests/test_checkvalues.py tests/test_history.py tests/test_fuel.py
review:
	$(PYTHON) review.py --port $(PORT)
test:
	$(PY) -m pytest -q
ui:
	$(PY) -m streamlit run src/cpigraph/ui/history_app.py --server.address 127.0.0.1 --server.port $(PORT)

.PHONY: package
package:
	$(PYTHON) scripts/package_review.py

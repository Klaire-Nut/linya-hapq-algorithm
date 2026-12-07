.PHONY: install test smoke run validate final report clean
install:
	pip install -e ".[dev]"
test:
	python -m pytest
smoke:
	hapq-sim smoke --out results/smoke
run:
	hapq-sim all --config config/default.yaml --out results/full --jobs 4
validate:
	hapq-sim validate
final:
	hapq-sim final --out results/final --jobs 4
	python scripts/build_final_report.py results/final
clean:
	rm -rf results/smoke results/full .pytest_cache

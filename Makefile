# Needs TEST_DATABASE_URL pointing at an empty database: it is wiped.
test:
	cd backend && ruff check . && pytest -q
eval:
	cd backend && python -m evals.run

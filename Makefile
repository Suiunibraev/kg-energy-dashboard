.PHONY: dev test build legacy geo
dev:      ## FastAPI + Next.js
	./scripts/dev.sh
test:     ## backend API + legacy core tests
	cd backend && python -m pytest -q
	python -m pytest -q tests
build:
	cd frontend && npm run build
legacy:   ## original Streamlit app
	streamlit run app.py
geo:      ## rebuild terrain and map assets (see docs/GEO_DATA.md)
	python tools/geo/build_geo_assets.py --raw /tmp/geo

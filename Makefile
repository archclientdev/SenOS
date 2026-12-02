PYTHON ?= python3

.PHONY: help check lint types test ui assets profile iso demo clean

help:
	@echo "make check    ruff, mypy và pytest"
	@echo "make ui       chạy thử giao diện bằng trình duyệt (cần Playwright)"
	@echo "make demo     mở trình cài đặt ở chế độ thử, không đụng vào ổ đĩa"
	@echo "make profile  dựng profile archiso (cần Arch)"
	@echo "make iso      tạo ISO (cần Arch và root)"
	@echo "make assets   vẽ lại hình nền và logo"

check: lint types test

lint:
	ruff check src tests scripts
	ruff format --check src tests scripts

types:
	mypy

test:
	$(PYTHON) -m pytest

ui:
	$(PYTHON) scripts/ui_walkthrough.py

demo:
	PYTHONPATH=src $(PYTHON) -m senos.installer --demo serve --open

assets:
	$(PYTHON) scripts/render_assets.py

profile:
	bash scripts/build-iso.sh --prepare-only

iso:
	sudo bash scripts/build-iso.sh

clean:
	rm -rf build out .pytest_cache .mypy_cache .ruff_cache
	find . -name __pycache__ -type d -prune -exec rm -rf {} +

# The public game only. The search keys and the approval page stay on your own computer.
FROM python:3.14-slim
WORKDIR /app
RUN pip install --no-cache-dir uv
ENV UV_PYTHON_DOWNLOADS=never UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-cache
# Files are named one by one, so .env can never end up in the image
COPY app.py ./
COPY .streamlit/config.toml .streamlit/config.toml
COPY buried buried
COPY screen screen
COPY data/deck.json data/sample_deck.json data/
CMD ["sh", "-c", "exec .venv/bin/streamlit run app.py --server.port=${PORT:-8080} --server.address=0.0.0.0 --server.headless=true"]

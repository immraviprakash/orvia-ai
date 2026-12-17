FROM python:3.12-slim
WORKDIR /app
COPY server/requirements.* ./
RUN pip install --no-cache-dir -r requirements.txt
ENV PYTHONDONTWRITEBYTECODE=1
RUN python -c "import urllib.request as u; root='https://huggingface.co/Xenova/all-MiniLM-L6-v2/resolve/751bff37182d3f1213fa05d7196b954e230abad9/'; u.urlretrieve(root+'tokenizer.json','tokenizer.json'); u.urlretrieve(root+'onnx/model_quantized.onnx','model.onnx')"
COPY --chmod=644 server/*.py ./
COPY server/policies ./policies
COPY server/*.sql ./

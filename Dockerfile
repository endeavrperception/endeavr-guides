FROM python:3.12-slim
WORKDIR /app
COPY .github/quality/site.py /app/
COPY site/ /app/site/
USER 65532:65532
CMD ["python", "-B", "site.py", "--smoke"]

#!/usr/bin/env bash
# Start the two local CPU SIE servers LabOrder uses. Model ids live in laborder/sie.py (MODELS).
set -e
sie-server serve --host 127.0.0.1 --port 8080 --device cpu -m intfloat/multilingual-e5-small,jinaai/jina-reranker-v2-base-multilingual &
sie-server serve --host 127.0.0.1 --port 8081 --device cpu -m urchade/gliner_multi-v2.1,knowledgator/opir-edge-multilang-v1.0,microsoft/Florence-2-base &
wait

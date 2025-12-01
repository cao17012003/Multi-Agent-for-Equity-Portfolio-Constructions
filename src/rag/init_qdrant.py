from qdrant_client import QdrantClient
from qdrant_client.models import Distance, VectorParams
import os
import sys

# Add project root to path
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "../../")))

from src.settings import get_qdrant_config

def init_qdrant():
    cfg = get_qdrant_config()
    url = cfg["url"]
    collection_name = cfg["collection"]
    dims = cfg["embedding_dims"]

    print(f"Connecting to Qdrant at {url}...")
    client = QdrantClient(url=url)

    if not client.collection_exists(collection_name):
        print(f"Creating collection '{collection_name}' with {dims} dimensions...")
        client.create_collection(
            collection_name=collection_name,
            vectors_config=VectorParams(size=dims, distance=Distance.COSINE),
        )
        print("✅ Collection created successfully.")
    else:
        print(f"ℹ️ Collection '{collection_name}' already exists.")

if __name__ == "__main__":
    init_qdrant()

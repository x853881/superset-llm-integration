"""Which model each side of an embedding search is sent with."""

from unittest.mock import MagicMock, patch

from waxwing.nltosqlandback import embedding_client
from waxwing.nltosqlandback.embedding_provider import EmbeddingProvider


def test_a_request_is_embedded_with_the_query_model_and_a_table_with_the_document_model():
    provider = EmbeddingProvider(model="doc-alias", query_model="query-alias", base_url="http://embed/v1")
    response = MagicMock()
    response.json.return_value = {"data": [{"embedding": [0.1]}], "usage": {}}
    with patch.object(embedding_client.requests, "post", return_value=response) as post:
        embedding_client.embed_query(provider, "orders")
        embedding_client.embed_documents(provider, ["sales.orders"])
    assert [call.kwargs["json"]["model"] for call in post.call_args_list] == ["query-alias", "doc-alias"]


def test_one_model_serves_both_sides_when_no_query_model_is_given():
    provider = EmbeddingProvider(model="nomic", base_url="http://embed/v1", document_prefix="d: ", query_prefix="q: ")
    response = MagicMock()
    response.json.return_value = {"data": [{"embedding": [0.1]}], "usage": {}}
    with patch.object(embedding_client.requests, "post", return_value=response) as post:
        embedding_client.embed_query(provider, "orders")
        embedding_client.embed_document(provider, "sales.orders")
    assert [call.kwargs["json"] for call in post.call_args_list] == [
        {"model": "nomic", "input": "q: orders"},
        {"model": "nomic", "input": "d: sales.orders"},
    ]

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


def test_each_side_s_extra_fields_go_in_its_requests():
    provider = EmbeddingProvider(
        model="cohere", base_url="http://embed/v1",
        document_extra={"input_type": "search_document"}, query_extra={"input_type": "search_query"},
    )
    response = MagicMock()
    response.json.return_value = {"data": [{"embedding": [0.1]}], "usage": {}}
    with patch.object(embedding_client.requests, "post", return_value=response) as post:
        embedding_client.embed_query(provider, "orders")
        embedding_client.embed_documents(provider, ["sales.orders"])
    assert [call.kwargs["json"] for call in post.call_args_list] == [
        {"input_type": "search_query", "model": "cohere", "input": "orders"},
        {"input_type": "search_document", "model": "cohere", "input": ["sales.orders"]},
    ]


def test_a_cached_vector_is_kept_apart_by_the_side_s_extra_fields():
    cache = MagicMock()
    cache.get.return_value = None
    provider = EmbeddingProvider(model="cohere", base_url="http://embed/v1", query_extra={"input_type": "search_query"})
    response = MagicMock()
    response.json.return_value = {"data": [{"embedding": [0.1]}], "usage": {}}
    with patch.object(embedding_client.requests, "post", return_value=response):
        embedding_client.embed_query(provider, "orders", cache)
        embedding_client.embed_query(EmbeddingProvider(model="cohere", base_url="http://embed/v1"), "orders", cache)
    kept = [call.args[1] for call in cache.get.call_args_list]
    assert kept[1] == "cohere" and kept[0].startswith("cohere (") and kept[0] != kept[1]


def test_a_plain_document_side_is_known_by_its_model_alone():
    assert EmbeddingProvider(model="embed-m", base_url="").document_identity == "embed-m"
    prefixed = EmbeddingProvider(model="embed-m", base_url="", document_prefix="d: ").document_identity
    extra = EmbeddingProvider(model="embed-m", base_url="", document_extra={"input_type": "search_document"}).document_identity
    assert len({"embed-m", prefixed, extra}) == 3 and "search_document" not in extra

"""Independent examples from the partner guide, checked 2026-10-02."""
import json
from pathlib import Path

import pytest


def test_registry_matches_current_live_snapshot_and_keeps_retired_ids_legacy_only():
    from happyfox_neironych import ACTIVE_MODELS, MODELS
    snapshot = json.loads(Path('docs/providers/neironych-models-20261205.json').read_text())
    assert set(ACTIVE_MODELS) == {row['id'] for row in snapshot['data']}
    assert len(ACTIVE_MODELS) == 54
    assert sum(model.kind == 'text' for model in ACTIVE_MODELS.values()) == 33
    assert sum(model.kind == 'image' for model in ACTIVE_MODELS.values()) == 12
    assert sum(model.kind == 'video' for model in ACTIVE_MODELS.values()) == 9
    assert MODELS['gpt-5.6-luna'].endpoint == '/v1/responses'
    assert MODELS['gpt-5.6-luna'].available is False
    assert 'gpt-5.6-luna' not in ACTIVE_MODELS
    assert ACTIVE_MODELS['claude-fable-5'].endpoint == '/v1/messages'
    assert ACTIVE_MODELS['gpt-6.2-sol'].endpoint == '/v1/responses'
    assert ACTIVE_MODELS['glm-5.3-flash'].endpoint == '/v1/chat/completions'


def test_seedance_first_last_uses_exact_documented_body():
    from happyfox_neironych import video_request
    request = video_request('seedance-2.5', 'Move between frames', key='operation-123', duration=4,
        ratio='adaptive', start_image='https://media.example/start.jpg', end_image='https://media.example/end.jpg')
    assert request.payload == {
        'model': 'seedance-2.5', 'prompt': 'Move between frames', 'duration': 4,
        'resolution': '720p', 'aspect_ratio': 'adaptive', 'n': 1,
        'start_image': {'url': 'https://media.example/start.jpg'},
        'end_image': {'url': 'https://media.example/end.jpg'},
    }
    restored = type(request).from_dict(request.to_dict())
    assert restored.body == request.body
    assert restored.key == 'operation-123'


@pytest.mark.parametrize('changes', [
    {'duration': 3}, {'duration': True}, {'resolution': '4k'}, {'ratio': 'adaptive'},
    {'end_image': 'https://media.example/end.png'},
    {'start_image': 'https://media.example/start.png', 'videos': ['https://media.example/ref.mp4']},
    {'images': ['https://media.example/ref.jpg'] * 31},
])
def test_seedance25_invalid_combinations_fail_without_a_provider_call(changes):
    from happyfox_neironych import ContractError, video_request
    args = {'duration': 4, 'ratio': '9:16', **changes}
    with pytest.raises(ContractError):
        video_request('seedance-2.5', 'scene', key='operation-123', **args)


def test_all_three_image_models_and_three_text_models_have_executable_requests():
    from happyfox_neironych import image_request, text_request
    for model in ('nano-banana-2', 'nano-banana-pro', 'gpt-image-2.5-sunburst'):
        request = image_request(model, 'Preserve the label "A&B"\nnext line', key='image-operation-123', images=['https://media.example/ref.jpg'])
        assert request.endpoint == '/v1/images/edits'
        assert request.payload['images'] == [{'image_url': 'https://media.example/ref.jpg'}]
        assert request.payload['response_format'] == 'b64_json'
        assert request.payload['prompt'] == 'Preserve the label "A&B"\nnext line'
    for model in ('glm-5.3-flash', 'gpt-6.2-sol', 'grok-4.5', 'claude-sonnet-5-5'):
        request = text_request(model, 'Explain', key='text-operation-123', instructions='Be clear')
        assert request.model.id == model
        assert 'reasoning' not in request.payload
        assert 'service_tier' not in request.payload
    assert image_request('gpt-image-2.5-sunburst', 'wide', key='image-key-123', ratio='16:9', resolution='4k').payload['size'] == '3840x2160'


@pytest.mark.parametrize('changes', [{'n': 5}, {'n': True}, {'images': ['https://media.example/a.png'] * 4}, {'ratio': '21:9'}, {'resolution': '8k'}])
def test_banana2_rejects_invalid_inputs(changes):
    from happyfox_neironych import ContractError, image_request
    with pytest.raises(ContractError):
        image_request('nano-banana-2', 'photo', key='image-operation-123', **changes)


def test_seedance25_edit_and_audio_only_are_supported():
    from happyfox_neironych import video_request
    edit = video_request('seedance-2.5', 'Replace sky in @Video 1', key='edit-operation-123', duration=-1, ratio='adaptive', mode='edit', videos=['https://media.example/v.mp4'])
    assert edit.payload['duration'] == -1
    assert edit.payload['omni_reference_task_type'] == 'edit'
    audio = video_request('seedance-2.5', 'Animate @Audio 1', key='audio-operation-123', duration=4, audios=['https://media.example/a.mp3'])
    assert audio.payload['reference_audios'] == [{'url': 'https://media.example/a.mp3'}]


@pytest.mark.parametrize('changes', [
    {'videos': ['https://media.example/v.mp4']}, {'audios': ['https://media.example/a.mp3']},
    {'start_image': 'https://media.example/a.png', 'images': ['https://media.example/b.png']},
    {'images': ['https://media.example/a.png'], 'resolution': '1080p'},
    {'duration': 16}, {'end_image': 'https://media.example/b.png'},
])
def test_grok_rejects_seedance_fields_and_invalid_reference_modes(changes):
    from happyfox_neironych import ContractError, video_request
    with pytest.raises(ContractError):
        video_request('grok-imagine-video-1.5', 'video', key='video-operation-123', **{'duration': 4, **changes})


@pytest.mark.parametrize('url', ['http://media.example/a.png', 'https://127.0.0.1/a.png', 'https://user:password@media.example/a.png'])
def test_credentials_and_private_media_origins_are_rejected(url):
    from happyfox_neironych import ContractError, video_request
    with pytest.raises(ContractError):
        video_request('seedance-2.0', 'video', key='video-operation-123', duration=4, images=[url])


def test_every_live_text_model_has_a_protocol_specific_request():
    from happyfox_neironych import TEXT_MODELS, MODELS, text_request

    for model in TEXT_MODELS:
        request = text_request(model, "Explain a safe database migration.", key="all-text-models-123")
        assert request.model.id == model
        assert request.endpoint == MODELS[model].endpoint
        assert request.payload["model"] == model
        if request.endpoint == "/v1/messages":
            assert request.payload["max_tokens"] > 0
            assert request.payload["messages"][0]["role"] == "user"
        elif request.endpoint == "/v1/chat/completions":
            assert request.payload["max_completion_tokens"] > 0
        else:
            assert request.payload["max_output_tokens"] > 0


def test_every_live_image_model_has_a_documented_generation_request():
    from happyfox_neironych import IMAGE_MODELS, image_request

    for model in IMAGE_MODELS:
        resolution = "1k" if model == "nano-banana-2-lite" else "2k"
        request = image_request(model, "A simple product photograph", key="all-image-models-123", resolution=resolution)
        assert request.model.id == model
        assert request.endpoint == "/v1/images/generations"
        assert request.payload["model"] == model
        assert request.payload["response_format"] == "b64_json"


def test_every_live_video_model_has_a_documented_generation_request():
    from happyfox_neironych import VIDEO_MODELS, video_request

    for model in VIDEO_MODELS:
        request = video_request(
            model,
            "A slow cinematic camera move",
            key="all-video-models-123",
            duration=5,
        )
        assert request.model.id == model
        assert request.endpoint == "/v1/videos/generations"
        assert request.payload["model"] == model
        assert request.payload["n"] == 1


def test_messages_vision_requires_base64_data_url():
    from happyfox_neironych import ContractError, text_request

    request = text_request(
        "claude-sonnet-5-5",
        "Describe the image.",
        key="claude-vision-123",
        images=["data:image/png;base64,aGVsbG8="],
    )
    block = request.payload["messages"][0]["content"][1]
    assert block["type"] == "image"
    assert block["source"]["type"] == "base64"
    with pytest.raises(ContractError, match="base64 data URL"):
        text_request(
            "claude-sonnet-5-5",
            "Describe the image.",
            key="claude-vision-456",
            images=["https://media.example/image.png"],
        )


def test_retired_model_cannot_be_used_for_new_paid_requests():
    from happyfox_neironych import ContractError, text_request

    with pytest.raises(ContractError, match="unavailable"):
        text_request("gpt-5.6-luna", "Hello", key="legacy-model-123")


def test_legacy_persisted_request_can_still_be_reconciled():
    from happyfox_neironych import PreparedRequest

    request = PreparedRequest(
        "/v1/responses",
        "legacy-operation-123",
        json.dumps({"model": "gpt-5.6-luna", "input": "previously submitted"}),
    )
    assert request.model.id == "gpt-5.6-luna"
    assert request.model.available is False


def test_seedance25_can_disable_audio_with_a_boolean():
    from happyfox_neironych import video_request

    request = video_request(
        "seedance-2.5",
        "A cinematic landscape",
        key="seedance-audio-123",
        duration=5,
        generate_audio=False,
    )
    assert request.payload["generate_audio"] is False


def test_seedance25_draft_and_draft_task_use_exact_documented_bodies():
    from happyfox_neironych import video_request

    preview = video_request(
        "seedance-2.5",
        "Preview a forest flyover",
        key="seedance-draft-123",
        duration=5,
        draft=True,
    )
    assert preview.payload == {
        "model": "seedance-2.5",
        "prompt": "Preview a forest flyover",
        "duration": 5,
        "draft": True,
    }
    continuation = video_request(
        "seedance-2.5",
        "",
        key="seedance-draft-task-123",
        draft_task={"id": "11111111-1111-4111-8111-111111111111"},
    )
    assert continuation.payload == {
        "model": "seedance-2.5",
        "draft_task": {"id": "11111111-1111-4111-8111-111111111111"},
    }


def test_seedance25_extend_omits_unspecified_aspect_ratio():
    from happyfox_neironych import video_request

    request = video_request(
        "seedance-2.5",
        "Continue the scene",
        key="seedance-extend-123",
        mode="extend",
        videos=["https://media.example/source.mp4"],
    )
    assert request.payload["omni_reference_task_type"] == "extend"
    assert "aspect_ratio" not in request.payload


def test_wan3_edit_omits_duration_and_aspect_ratio():
    from happyfox_neironych import video_request

    request = video_request(
        "wan-3",
        "Warm the colours",
        key="wan-edit-123",
        mode="edit",
        ratio=None,
        videos=["https://media.example/source.mp4"],
    )
    assert "duration" not in request.payload
    assert "aspect_ratio" not in request.payload
    assert request.payload["omni_reference_task_type"] == "edit"


def test_minimax_frames_use_adaptive_ratio_and_768p_default():
    from happyfox_neironych import video_request

    request = video_request(
        "minimax-h3",
        "Move smoothly between frames",
        key="minimax-frames-123",
        start_image="https://media.example/start.png",
        end_image="https://media.example/end.png",
    )
    assert request.payload["resolution"] == "768p"
    assert request.payload["aspect_ratio"] == "adaptive"


def test_kling_reference_mode_allows_adaptive_ratio_and_audio_toggle():
    from happyfox_neironych import video_request

    request = video_request(
        "kling-4.0",
        "Follow the motion",
        key="kling-ref-123",
        images=["https://media.example/ref.png"],
        ratio="adaptive",
        generate_audio=False,
    )
    assert request.payload["aspect_ratio"] == "adaptive"
    assert request.payload["generate_audio"] is False


def test_documented_endpoint_map_matches_every_registered_model():
    from happyfox_neironych import ACTIVE_MODELS

    snapshot = json.loads(Path("docs/providers/neironych-model-endpoints-20261205.json").read_text())
    assert snapshot["count"] == len(ACTIVE_MODELS)
    assert set(snapshot["models"]) == set(ACTIVE_MODELS)
    for model_id, spec in ACTIVE_MODELS.items():
        documented = snapshot["models"][model_id]
        assert documented["endpoint"] == spec.endpoint
        assert documented["kind"] == spec.kind

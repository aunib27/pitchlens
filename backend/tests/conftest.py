from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pitch_replay.synthetic import synthetic_clip

from pitchlens.config import Settings
from pitchlens.data.preprocess import preprocess_clip
from pitchlens.main import create_app


@pytest.fixture(scope="session")
def clip():
    # 25 s at 25 fps = 625 frames: three chunks, the last one partial.
    return synthetic_clip(seconds=25.0)


@pytest.fixture(scope="session")
def data_dir(tmp_path_factory, clip) -> Path:
    folder = tmp_path_factory.mktemp("data")
    preprocess_clip(clip, folder, "synthetic-test", "Test clip")
    return folder


@pytest.fixture()
def client(data_dir) -> TestClient:
    return TestClient(create_app(Settings(data_dir=data_dir, cors_origins=[])))

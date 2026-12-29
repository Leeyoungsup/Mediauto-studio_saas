"""Populate Precise results for existing H&E collections, cover slides first."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.ai_pipelines.precise_he import PROJECTS, cached, generate, load_model
from app.config import settings
from app.review_examples import find_source

if __name__ == "__main__":
    models = {}
    sources = []
    for project, organ in PROJECTS.items():
        cover = find_source(project)
        for path in (Path(settings.UPLOAD_DIR) / project).rglob("*"):
            if path.is_file() and path.suffix.lower() in settings.SUPPORTED_EXTENSIONS:
                sources.append((path != cover, path.stat().st_size, organ, path))
    for other, _, organ, path in sorted(sources):
        if cached(path, organ):
            continue
        if organ not in models:
            models[organ] = load_model(organ)

        def progress(i, total):
            if i % 200 == 0:
                print(organ, "collection" if other else "cover", i, total, flush=True)

        data = generate(path, organ, models[organ], progress)
        print("saved", organ, len(data["heatmaps"]), flush=True)

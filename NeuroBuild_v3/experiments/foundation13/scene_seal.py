"""Materialize scene and oracle bytes before writing reference submissions."""
import json
from pathlib import Path
import sys

if __name__ == '__main__':
    sys.path.insert(0,str(Path(__file__).resolve().parent))

from paths13 import RUN
from scenes13 import SCENES
from truth13 import specs, table, HAND
from input13 import messages


def scene_data():
    texts = {str(f)+i: messages(row, row[i], 'A')[1]['content']
             for f,row in SCENES.items() for i in 'ab'}
    return dict(scenes=SCENES, texts=texts, specs=specs(), truth=table(), hand=HAND)


if __name__ == '__main__':
    raw = json.dumps(scene_data(), ensure_ascii=False, separators=(',',':'), allow_nan=False).encode()
    with (RUN/'scenes.json').open('xb') as stream:
        stream.write(raw)

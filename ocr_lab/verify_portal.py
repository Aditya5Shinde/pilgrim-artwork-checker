"""Run the frozen study inputs through an isolated portal, without Gemini."""
import json
import tempfile
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from app import create_app
from .rapid_trials import OUT, ROOT, photo_cases, compact


def main():
    cases = json.loads((OUT/'runs.json').read_text(encoding='utf8'))['cases']
    photos = {f: q for _, f, q in photo_cases()}
    folders = {'Original': ROOT/'data/artworks', 'Generated': ROOT/'output/upload-proofs',
               'Photo': ROOT.parent/'New folder'}
    with tempfile.TemporaryDirectory() as d, patch('app.assess', return_value='REVIEW'):
        client = TestClient(create_app(d), headers={'x-review': '1'})
        (ROOT/'local/workspace.json').write_text(client.get('/api/workspace').text, encoding='utf8')
        password = json.loads((Path(d)/'reviewers.json').read_text())['designer']
        client.post('/api/login', json=dict(name='designer', password=password)).raise_for_status()
        matches = hits = 0
        for case in cases:
            f = case['file']
            path = folders[case['group']]/f
            r = client.post('/api/upload', data={'code': case['base']['code'] or '_unmatched'},
                            files={'file': (f, path.read_bytes())})
            r.raise_for_status()
            rec = r.json()
            report = rec['report']
            ocr = report['ocr']
            if f in photos:
                score = sum(compact(a) in compact(ocr['text']) for a in photos[f])
                hits += score
                print(f[:5], ocr['layout'], ocr['method'], ocr['recovery'], score, flush=True)
                client.get('/api/packs/'+rec['pack']+'/1/image').raise_for_status()
            else:
                same = case['base']['report']['findings'] == report['findings']
                matches += same
                print(f[:6], ocr['layout'], len(report['findings']), same, flush=True)
        print('Proofs unchanged', matches, 'Photo text matches', hits, flush=True)
        assert matches == 16 and hits == 80


if __name__ == "__main__":
    main()

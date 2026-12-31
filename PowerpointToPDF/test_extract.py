import zipfile, shutil
from pathlib import Path

fn = r'c:\Users\chris\Desktop\AADocs\Fall 2024\Foundations in Anesthesia\FNDNs Inhaled anesthesia student version (4).pptx'
out_dir = Path(r'c:\Users\chris\Desktop\AADocs\_temp_test')
out_dir.mkdir(parents=True, exist_ok=True)

with zipfile.ZipFile(fn, 'r') as zf:
    media = 'ppt/media/media1.m4a'
    if media in zf.namelist():
        out = out_dir / 'media1.m4a'
        with zf.open(media) as src, open(str(out), 'wb') as dst:
            shutil.copyfileobj(src, dst)
        print(f'Extracted: {out}')
        print(f'Exists: {out.exists()}')
        print(f'Size: {out.stat().st_size}')
    else:
        print(f'Not found in ZIP: {media}')
        all_media = [n for n in zf.namelist() if 'media' in n.lower()]
        print('Available media:', all_media[:10])
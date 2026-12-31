import zipfile, xml.etree.ElementTree as ET
from pathlib import Path

fn = r'c:\Users\chris\Desktop\AADocs\MCW Fall 2024\Clinical Apps and Sim\Planning for General Anesthesia audio (1) (1) [Autosaved].pptx'

with zipfile.ZipFile(fn, 'r') as zf:
    all_names = zf.namelist()
    print("=== ALL ZIP ENTRIES ===")
    for n in all_names:
        print(f"  {n}")
    
    print("\n=== SLIDE FILES ===")
    slide_files = sorted([n for n in all_names if n.startswith('ppt/slides/slide') and n.endswith('.xml')])
    for sf in slide_files:
        print(f"\n  {sf}")
        stem = Path(sf).stem
        rels_path = f'ppt/slides/_rels/{stem}.xml.rels'
        if rels_path in all_names:
            print(f"    RELS file: {rels_path}")
            rels_xml = zf.read(rels_path)
            root = ET.fromstring(rels_xml)
            for rel in root:
                rt = rel.get('Type', '')
                target = rel.get('Target', '')
                rid = rel.get('Id', '')
                print(f"      {rid}: type={rt.split('/')[-1]}, target={target}")
        else:
            print(f"    No RELS file")
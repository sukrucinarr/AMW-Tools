import sys, json, os, time; from ultralytics import YOLO
R = os.environ.get('WSP_ROOT', os.path.dirname(os.path.dirname(os.path.abspath(__file__)))); out = {}
for model, yml in [('yolov8n.pt', 'data/coco80.yaml')] + [(m, 'data/coco81.yaml') for m in sys.argv[1:]]:
    t0 = time.time(); r = YOLO(f'{R}/{model}').val(data=f'{R}/{yml}', imgsz=640, batch=16, device='mps', plots=False, verbose=False, project=f'{R}/runs/coco', name=os.path.basename(model), exist_ok=True)
    ci = list(r.box.ap_class_index); keep = [i for i, c in enumerate(ci) if c < 80]
    out[model] = {'mAP50-95_80cls': round(float(r.box.ap[keep].mean()), 4), 'mAP50_80cls': round(float(r.box.ap50[keep].mean()), 4), 'n_classes_scored': len(keep), 's': round(time.time() - t0)}
    print(model, out[model], flush=True)
json.dump(out, open(f'{R}/runs/coco_check.json', 'w'), indent=1)

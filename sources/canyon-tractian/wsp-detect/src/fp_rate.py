"""False-positive rate of the new class on COCO val images (which contain none of the new objects).
Reports, per model, the share of images with >=1 new-class detection at conf 0.5 and the mean count per image."""
import os, json, random, sys; from ultralytics import YOLO
R = os.environ.get('WSP_ROOT', os.path.dirname(os.path.dirname(os.path.abspath(__file__)))); C = f'{R}/data/coco/coco'
imgs = [l.strip() for l in open(f'{C}/val_list.txt') if l.strip()]; random.seed(0); samp = random.sample(imgs, int(sys.argv[1]) if len(sys.argv) > 1 else 500)
samp = [p if os.path.exists(p) else f'{C}/images/val2017/' + os.path.basename(p) for p in samp]
models = {'forklift hand 10 photos': 'runs/forklift_diff_k10_s0_bgc50.pt', 'forklift hand 1 photo': 'runs/forklift_diff_k1_s0_bgc50.pt', 'tank hand 1 photo': 'runs/tank_lda_k1_s0_bgc50.pt', 'tank hand 10 photos': 'runs/tank_lda_k10_s0_bgc50.pt', 'helicopter hand 1 photo': 'runs/helicopter_diff_k1_s0_bgc50.pt', 'helicopter hand 10 photos': 'runs/helicopter_diff_k10_s0_bgc50.pt',
          'forklift fine-tune 10 photos': 'runs/ft/forklift_ft_k10_s0_e60_f0/weights/last.pt', 'tank fine-tune 10 photos': 'runs/ft/tank_ft_k10_s0_e60_f0/weights/last.pt', 'helicopter fine-tune 10 photos': 'runs/ft/helicopter_ft_k10_s0_e60_f0/weights/last.pt'}
out = {}
for name, mp in models.items():
    m = YOLO(f'{R}/{mp}'); n_img = 0; n_det = 0
    for i in range(0, len(samp), 32):
        for r in m.predict(samp[i:i + 32], imgsz=640, conf=0.5, iou=0.5, verbose=False, device='cpu'):
            k = int((r.boxes.cls == 80).sum()); n_det += k; n_img += k > 0
    out[name] = {'images': len(samp), 'share_images_with_fp': round(n_img / len(samp), 3), 'fp_per_image': round(n_det / len(samp), 3)}
    print(name, out[name], flush=True)
json.dump(out, open(f'{R}/runs/fp_rate.json', 'w'), indent=1)

import torch
import time
import copy
import datetime
import numpy as np
from typing import Dict, List
from collections import defaultdict, OrderedDict

from pritti.autoencoder.modeling.models.lvae.lvae_config import LVAEConfig
from pritti.preprocessing.raw_feature_processing import (
    get_transformation_matrix,
    vertices_and_faces,
    transform_vertices,
)
from pritti.common.features.primitive_vector_feature import (
    PrimitiveVectorElement,
    NON_GROUND_PRIMITIVES,
)
from pritti.common.features.indices_feature import Index
from pritti.autoencoder.modeling.metrics.abstract_metric import AbstractMetric
from pritti.common.features.utils.types import FeaturesType, TargetsType
from pritti.autoencoder.modeling.metrics.omni3d_utils import (
    box3d_overlap,
    reorder_vertices,
)


class Omni3DParams:
    """
    Params for the Omni evaluation API
    """

    def setDet3DParams(self):
        self.sceneIds = []
        self.catIds = [
            "vegetation_cuboid",
            "vehicle_big",
            "vehicle_small",
            "two_wheelers",
            "human",
            "construction_big",
            "construction_small",
            "pole",
            "traffic_control",
            "object",
        ]

        # np.arange causes trouble.  the data point on arange is slightly larger than the true value
        self.iouThrs = np.linspace(0.05, 0.5, int(np.round((0.5 - 0.05) / 0.05)) + 1, endpoint=True)

        self.recThrs = np.linspace(0.0, 1.00, int(np.round((1.00 - 0.0) / 0.01)) + 1, endpoint=True)

        self.maxDets = [1, 10, 178]
        self.areaRng = [[0, 1e5], [0, 10], [10, 35], [35, 1e5]]
        self.areaRngLbl = ["all", "near", "medium", "far"]
        self.useCats = 1

    def __init__(self):

        self.setDet3DParams()


class Omni3DMetrics(AbstractMetric):

    def __init__(self):
        """
        Initializes the class
        """

        pass

    def prepare(self, gt_primitive_vectors, pred_primitive_vectors, indices):
        lvae_config = LVAEConfig()

        vertices, _ = vertices_and_faces["box"]

        unique_sample_indices = set()

        for gt_primitive_vector, pred_primitive_vector, index in zip(
            gt_primitive_vectors.clone().unpack(),
            pred_primitive_vectors.clone().unpack(),
            indices.clone().unpack(),
        ):

            sample_index = str(index.index.item())
            unique_sample_indices.add(sample_index)

            gt_primitive_vector = gt_primitive_vector.torch_to_numpy(apply_sigmoid=False)
            gt_primitive_vector = gt_primitive_vector.denormalize(lvae_config)

            pred_primitive_vector = pred_primitive_vector.torch_to_numpy(apply_sigmoid=True)
            pred_primitive_vector = pred_primitive_vector.denormalize(lvae_config)

            for primitive in NON_GROUND_PRIMITIVES:

                if primitive == "vegetation_ellipsoid":
                    continue

                # gt_line_sets = []
                # pred_line_sets = []

                gt_primitive_vector_element: PrimitiveVectorElement = getattr(gt_primitive_vector, primitive)
                pred_primitive_vector_element: PrimitiveVectorElement = getattr(pred_primitive_vector, primitive)

                for idx, (gt_states, gt_p) in enumerate(
                    zip(
                        gt_primitive_vector_element.states,
                        gt_primitive_vector_element.mask,
                    )
                ):

                    if gt_p:

                        # Get the x-coordinate of the box's center
                        center_location_x = gt_states[0]

                        # Get vertices
                        transformation_matrix = get_transformation_matrix(gt_states)
                        vertices_final = transform_vertices(vertices, transformation_matrix)
                        vertices_final_reordered = reorder_vertices(vertices_final)  # array of shape (8,3)

                        self._gts[sample_index, primitive].append(
                            {
                                "bbox3D": vertices_final_reordered,
                                "depth": center_location_x,
                                "id": (idx + 1),
                                "score": -1.0,
                            }  # excluding 0 from ids since it is a placeholder for unmatched PRED boxes
                        )  # GT boxes do not have a score
                        # gt_line_sets.append(check_reordering(vertices_final_reordered))

                # Visualize the lines
                # o3d.visualization.draw_geometries(gt_line_sets, window_name="Ground Truth")

                for idx, (pred_states, pred_p) in enumerate(
                    zip(
                        pred_primitive_vector_element.states,
                        pred_primitive_vector_element.mask,
                    )
                ):

                    # Get the x-coordinate of the box's center
                    center_location_x = pred_states[0]

                    # Get vertices
                    transformation_matrix = get_transformation_matrix(pred_states)
                    vertices_final = transform_vertices(vertices, transformation_matrix)
                    vertices_final_reordered = reorder_vertices(vertices_final)  # array of shape (8,3)

                    self._preds[sample_index, primitive].append(
                        {
                            "bbox3D": vertices_final_reordered,
                            "depth": center_location_x,
                            "id": (idx + 1),
                            "score": float(pred_p),
                        }
                    )
                    # pred_line_sets.append(check_reordering(vertices_final_reordered))

                # Visualize the lines
                # o3d.visualization.draw_geometries(pred_line_sets, window_name="Predicted")

        self.params.sceneIds = list(unique_sample_indices)

        self.evalScenes = defaultdict(list)  # per-scene per-category evaluation results
        self.eval = {}  # accumulated evaluation results

        return

    def computeIoU(self, sample_index: str, cat: str):
        """
        ComputeIoU computes the IoUs by sorting based on "score"
        for either 2D boxes (in 2D mode) or 3D boxes (in 3D mode)
        """

        MAX_DTS_CROSS_GTS_FOR_IOU3D = 0

        gt = self._gts[sample_index, cat]
        pred = self._preds[sample_index, cat]

        if len(gt) == 0 and len(pred) == 0:
            return []

        inds = np.argsort([-p["score"] for p in pred], kind="mergesort")
        pred = [pred[i] for i in inds]  # highest to lowest scores (i.e., predicted probabilities of existence)

        g = [g["bbox3D"] for g in gt]
        p = [p["bbox3D"] for p in pred]

        if len(p) > 0 and len(g) > 0:

            # For 3D eval, we want to run IoU in CUDA if available
            if torch.cuda.is_available() and len(p) * len(g) < MAX_DTS_CROSS_GTS_FOR_IOU3D:
                device = torch.device("cuda:0")
            else:
                device = torch.device("cpu")

            pp = torch.tensor(np.array(p), device=device, dtype=torch.float32)  # (num_x_queries, 8, 3)
            gg = torch.tensor(np.array(g), device=device, dtype=torch.float32)  # (num_gt, 8, 3)

            ious = box3d_overlap(pp, gg).cpu().numpy()  # (num_x_queries, num_gt)

        else:
            ious = []

        return ious

    def evaluateScene(self, sample_index: str, cat: str, aRng: List[float], maxDet: int):
        """
        Perform evaluation for single category and scene
        Returns:
            dict (single scene results)
        """

        p = self.params

        gt = self._gts[sample_index, cat]  # list of dicts with keys bbox3D, depth, id, and score
        pred = self._preds[sample_index, cat]

        if len(gt) == 0 and len(pred) == 0:
            return None

        for g in gt:
            if g["depth"] < aRng[0] or g["depth"] > aRng[1]:
                g["_ignore"] = 1
            else:
                g["_ignore"] = 0

        # sort pred highest score first, sort gt ignore last
        gt_inds = np.argsort([g["_ignore"] for g in gt], kind="mergesort")  # valid ones first, ignored ones last
        gt = [gt[i] for i in gt_inds]
        pred_inds = np.argsort(
            [-p["score"] for p in pred], kind="mergesort"
        )  # highest scores (i.e., predicted probabilities of existence) first
        pred = [pred[i] for i in pred_inds[0:maxDet]]

        # load computed ious  # TODO: Commented this out because it was throwing error. Used instead the version from COCOEval below
        # ious = (
        # self.ious[sample_index, cat][0][:gt_inds]
        # if len(self.ious[sample_index, cat][0]) > 0
        # else self.ious[sample_index, cat][0]
        # )

        # load computed ious
        ious = (
            self.ious[sample_index, cat][:, gt_inds]
            if len(self.ious[sample_index, cat]) > 0
            else self.ious[sample_index, cat]
        )  # ious: array of shape (num_x_queries, num_gt) with the columns reordered to prioritize GT boxes that are NOT ignored

        """
        if self.eval_prox:
            in_prox = (
                self.ious[sample_index, cat][1][gt_inds]
                if len(self.ious[sample_index, cat][1]) > 0
                else self.ious[sample_index, cat][1]
            )
        """

        T = len(p.iouThrs)  # 10
        G = len(gt)  # num_gt
        D = len(pred)  # min(num_x_queries, maxDet = 178)
        gtm = np.zeros((T, G))  # (T, num_gt)
        predm = np.zeros((T, D))  # (T, num_x_queries)
        gtIg = np.array([g["_ignore"] for g in gt])  # (num_gt, )
        predIg = np.zeros((T, D))  # (T, num_x_queries)

        # Matching process
        if not len(ious) == 0:
            for t_ind, t in enumerate(p.iouThrs):
                for pred_ind, p in enumerate(pred):  # starting from the most confident PRED boxes

                    # information about best match so far (m=-1 -> unmatched)
                    iou = min([t, 1 - 1e-10])
                    m = -1  # index of the best-matching GT box found so far

                    for gt_ind, g in enumerate(gt):
                        # in case of proximity evaluation, if not in proximity continue
                        # if self.eval_prox and not in_prox[dind, gind]:
                        # continue

                        # if this gt already matched, continue
                        if gtm[t_ind, gt_ind] > 0:
                            continue

                        # stop when you detect the first gt ignore box, because then all will be ignore as well (due to the sorting of gt)
                        if m > -1 and gtIg[m] == 0 and gtIg[gt_ind] == 1:
                            break

                        # continue to next gt unless better match made
                        if ious[pred_ind, gt_ind] < iou:  # not strong enough match -> continue to the next GT box
                            continue

                        # if match successful and best so far, store appropriately
                        iou = ious[pred_ind, gt_ind]
                        m = gt_ind

                    # if not match made continue
                    if m == -1:
                        continue

                    # else store id of match for both pred and gt
                    predIg[t_ind, pred_ind] = gtIg[m]
                    predm[t_ind, pred_ind] = gt[m]["id"]
                    gtm[t_ind, m] = p["id"]

        # set unmatched detections outside of area range to ignore
        a = np.array([p["depth"] < aRng[0] or p["depth"] > aRng[1] for p in pred]).reshape(
            (1, len(pred))
        )  # (1, num_x_queries) boolean array containing True if a predicted box is outside of the area range

        # If a prediction did not match anything (predm == 0) AND it was out-of-range OR if it was matched to a GT box that was ignored, then mark it as ignored
        predIg = np.logical_or(predIg, np.logical_and(predm == 0, np.repeat(a, T, 0)))

        # in case of proximity evaluation, ignore detections which are far from gt regions
        # if self.eval_prox and len(in_prox) > 0:
        # dt_far = in_prox.any(1) == 0
        # dtIg = np.logical_or(dtIg, np.repeat(dt_far.reshape((1, len(dt))), T, 0))

        # store results for given image and category
        return {
            "sample_index": sample_index,
            "category": cat,
            "aRng": aRng,
            "maxDet": maxDet,
            "predIds": [p["id"] for p in pred],
            "gtIds": [g["id"] for g in gt],
            "predMatches": predm,
            "gtMatches": gtm,
            "predScores": [p["score"] for p in pred],
            "gtIgnore": gtIg,
            "predIgnore": predIg,
        }

    def evaluate(self):
        """
        Run per scene evaluation and store results (a list of dict) in self.evalScenes
        """

        # print("Running per scene evaluation...")

        p = self.params

        tic = time.time()

        # loop through images, area range, max detection number
        self.ious = {
            (sample_index, cat): self.computeIoU(sample_index, cat) for sample_index in p.sceneIds for cat in p.catIds
        }  # self.ious[(sample_index, cat)] is either an empty list [] (e.g., if there are no GT boxes of this category) or a numpy array of shape (num_x_queries, num_GT)

        p.maxDets = sorted(p.maxDets)
        self.params = p
        maxDet = p.maxDets[-1]

        self.evalScenes = [
            self.evaluateScene(sample_index, cat, areaRng, maxDet)
            for cat in p.catIds
            for areaRng in p.areaRng
            for sample_index in p.sceneIds
        ]  # list (len = #cats * #scenes * #areaRngs) of dict

        self._paramsEval = copy.deepcopy(self.params)

        toc = time.time()
        # print("DONE (t={:0.2f}s).".format(toc - tic))

    def accumulate(self, p=None):
        """
        Accumulate per image evaluation results and store the result in self.eval
        :param p: input params for evaluation
        :return: None
        """

        # print("Accumulating evaluation results...")
        assert self.evalScenes, "Please run evaluate() first"

        tic = time.time()

        # allows input customized parameters
        if p is None:
            p = self.params

        T = len(p.iouThrs)  # 10
        R = len(p.recThrs)  # 101
        K = len(p.catIds)  # 10 (all - "vegetation ellipsoid")
        A = len(p.areaRng)  # 4
        M = len(p.maxDets)  # 3

        precision = -np.ones((T, R, K, A, M))  # Note: precision and recall==-1 for settings with no GT objects
        recall = -np.ones((T, K, A, M))
        scores = -np.ones((T, R, K, A, M))

        # create dictionary for future indexing
        _pe = self._paramsEval

        setK = set(_pe.catIds)
        setA = set(map(tuple, _pe.areaRng))
        setM = set(_pe.maxDets)
        setI = set(_pe.sceneIds)

        # get inds to evaluate
        cat_list = [k for n, k in enumerate(p.catIds) if k in setK]
        k_list = [n for n, k in enumerate(p.catIds) if k in setK]
        m_list = [m for n, m in enumerate(p.maxDets) if m in setM]
        a_list = [n for n, a in enumerate(map(lambda x: tuple(x), p.areaRng)) if a in setA]
        i_list = [n for n, i in enumerate(p.sceneIds) if i in setI]

        I0 = len(_pe.sceneIds)  # bs
        A0 = len(_pe.areaRng)  # 4 (all, near, medium, far)

        has_precomputed_evals = not (self.evals_per_cat_area is None)

        if has_precomputed_evals:
            evals_per_cat_area = self.evals_per_cat_area
        else:
            evals_per_cat_area = {}

        # retrieve E at each category, area range, and sceneID
        for k, (k0, cat) in enumerate(zip(k_list, cat_list)):
            Nk = k0 * A0 * I0
            for a, a0 in enumerate(a_list):
                Na = a0 * I0

                if has_precomputed_evals:
                    E = evals_per_cat_area[(cat, a)]

                else:
                    E = [
                        self.evalScenes[Nk + Na + i] for i in i_list
                    ]  # E: list of len bs. retrieves all the dicts from self.evalScenes that have category equal to cat and area equal to a0 and varying scene IDs
                    E = [e for e in E if not e is None]
                    evals_per_cat_area[(cat, a)] = E

                if len(E) == 0:
                    continue

                for m, maxDet in enumerate(m_list):

                    predScores = np.concatenate([e["predScores"][0:maxDet] for e in E])  # (maxDet * bs, )

                    # different sorting method generates slightly different results.
                    # mergesort is used to be consistent as Matlab implementation.
                    inds = np.argsort(-predScores, kind="mergesort")
                    predScoresSorted = predScores[inds]

                    predm = np.concatenate([e["predMatches"][:, 0:maxDet] for e in E], axis=1)[
                        :, inds
                    ]  # (num_iou_thresholds, maxDet * bs)
                    predIg = np.concatenate([e["predIgnore"][:, 0:maxDet] for e in E], axis=1)[
                        :, inds
                    ]  # (num_iou_thresholds, maxDet * bs)
                    gtIg = np.concatenate(
                        [e["gtIgnore"] for e in E]
                    )  # (num_gt_scene_1 + num_gt_scene_2 + .... + num_gt_scene_bs, )
                    npig = np.count_nonzero(gtIg == 0)  # total number of GT instances that are not ignored

                    if (
                        npig == 0
                    ):  # if all gt boxes from all scenes need to be ignored for that particular areaRng OR there are no GT boxes for this particular cat, then continue
                        continue

                    tps = np.logical_and(
                        predm, np.logical_not(predIg)
                    )  # (num_iou_thresholds, maxDet * bs). A prediction must match a GT and not be ignored
                    fps = np.logical_and(
                        np.logical_not(predm), np.logical_not(predIg)
                    )  # (num_iou_thresholds, maxDet * bs). A prediction must not match any GT box and not be ignored

                    tp_sum = np.cumsum(tps, axis=1).astype(dtype=float)  # (num_iou_thresholds, maxDet * bs)
                    fp_sum = np.cumsum(fps, axis=1).astype(dtype=float)  # (num_iou_thresholds, maxDet * bs)

                    for t, (tp, fp) in enumerate(zip(tp_sum, fp_sum)):
                        tp = np.array(tp)  # (maxDet * bs, ). TPs for a particular IoU threshold
                        fp = np.array(fp)  # (maxDet * bs, ). TPs for a particular IoU threshold
                        nd = len(tp)  # maxDet * bs
                        rc = tp / npig  # (maxDet * bs, )
                        pr = tp / (fp + tp + np.spacing(1))  # (maxDet * bs, )
                        q = np.zeros((R,))  # interpolated precision at each recall threshold
                        ss = np.zeros((R,))

                        if nd:
                            recall[t, k, a, m] = rc[-1]  # t: IoU threshold, k: category, a: areaRng, m: maxDet

                        else:
                            recall[t, k, a, m] = 0

                        # numpy is slow without cython optimization for accessing elements
                        # use python array gets significant speed improvement
                        pr = pr.tolist()
                        q = q.tolist()

                        for i in range(nd - 1, 0, -1):
                            if pr[i] > pr[i - 1]:
                                pr[i - 1] = pr[i]

                        inds = np.searchsorted(rc, p.recThrs, side="left")

                        try:
                            for ri, pi in enumerate(inds):
                                q[ri] = pr[pi]
                                ss[ri] = predScoresSorted[pi]
                        except:
                            pass

                        precision[t, :, k, a, m] = np.array(q)
                        scores[t, :, k, a, m] = np.array(ss)

        self.evals_per_cat_area = evals_per_cat_area

        self.eval = {
            "params": p,
            "counts": [T, R, K, A, M],
            "date": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "precision": precision,
            "recall": recall,
            "scores": scores,
        }

        toc = time.time()
        # print("DONE (t={:0.2f}s).".format(toc - tic))

        return

    def summarize(self):
        """
        Compute and display summary metrics for evaluation results.
        Note this functin can *only* be applied on the default parameter setting
        """

        def _summarize(ap=1, iouThr=None, areaRng="all", maxDets=178, log_str=""):
            p = self.params
            eval = self.eval

            iStr = " {:<18} {} @[ IoU={:<9} | depth={:>6s} | maxDets={:>3d} ] = {:0.3f}"

            titleStr = "Average Precision" if ap == 1 else "Average Recall"
            typeStr = "(AP)" if ap == 1 else "(AR)"

            iouStr = (
                "{:0.2f}:{:0.2f}".format(p.iouThrs[0], p.iouThrs[-1]) if iouThr is None else "{:0.2f}".format(iouThr)
            )

            aind = [i for i, aRng in enumerate(p.areaRngLbl) if aRng == areaRng]
            mind = [i for i, mDet in enumerate(p.maxDets) if mDet == maxDets]

            if ap == 1:

                # dimension of precision: [TxRxKxAxM]
                s = eval["precision"]

                # IoU
                if iouThr is not None:
                    t = np.where(np.isclose(iouThr, p.iouThrs.astype(float)))[0]
                    s = s[t]

                s = s[
                    :, :, :, aind, mind
                ]  # mean across all iou thresholds (unless one specified), all recall thresholds, and all categories

            else:
                # dimension of recall: [TxKxAxM]
                s = eval["recall"]
                if iouThr is not None:
                    t = np.where(iouThr == p.iouThrs)[0]
                    s = s[t]
                s = s[:, :, aind, mind]

            if len(s[s > -1]) == 0:  # -1 for the precision of absent categories
                mean_s = -1

            else:
                mean_s = np.mean(
                    s[s > -1]
                )  # ignore classes that have no GT objects (either because no GT objects exist or because all of them were ignored)

            if log_str != "":
                log_str += "\n"

            log_str += iStr.format(titleStr, typeStr, iouStr, areaRng, maxDets, mean_s)

            return mean_s, log_str

        def _summarizeDets():

            params = self.params

            # the thresholds here, define the thresholds printed in `derive_omni_results`
            thres = [0.15, 0.25, 0.50]

            stats = np.zeros((7,))

            # AP
            stats[0], log_str = _summarize(1)

            # AP15
            stats[1], log_str = _summarize(1, iouThr=thres[0], maxDets=params.maxDets[2], log_str=log_str)

            # AP25
            stats[2], log_str = _summarize(1, iouThr=thres[1], maxDets=params.maxDets[2], log_str=log_str)

            # AP50
            stats[3], log_str = _summarize(1, iouThr=thres[2], maxDets=params.maxDets[2], log_str=log_str)

            # APn
            stats[4], log_str = _summarize(
                1,
                areaRng=params.areaRngLbl[1],
                maxDets=params.maxDets[2],
                log_str=log_str,
            )

            # APm
            stats[5], log_str = _summarize(
                1,
                areaRng=params.areaRngLbl[2],
                maxDets=params.maxDets[2],
                log_str=log_str,
            )

            # APf
            stats[6], log_str = _summarize(
                1,
                areaRng=params.areaRngLbl[3],
                maxDets=params.maxDets[2],
                log_str=log_str,
            )

            return stats, log_str

        if not self.eval:
            raise Exception("Please run accumulate() first")

        stats, log_str = _summarizeDets()
        self.stats = stats

        metrics = [
            "AP3D",
            "AP3D@15",
            "AP3D@25",
            "AP3D@50",
            "AP3D-N",
            "AP3D-M",
            "AP3D-F",
        ]

        results3D = {
            metric: torch.tensor(self.stats[idx] * 100 if self.stats[idx] >= 0 else float("nan"))
            for idx, metric in enumerate(metrics)
        }

        # dimension of precision: [TxRxKxAxM]
        precisions = self.eval["precision"]

        # AP per cat. (all areaRngs, maxDets = 178)
        for idx, name in enumerate(self.params.catIds):
            precision = precisions[:, :, idx, 0, -1]
            precision = precision[precision > -1]
            ap = np.mean(precision) if precision.size else float("nan")
            results3D.update({"AP3D-" + "{}".format(name): torch.tensor(ap * 100)})

        return results3D

    def compute(
        self, predictions: FeaturesType, targets: TargetsType, matchings: TargetsType
    ) -> Dict[str, torch.Tensor]:
        """Inherited, see superclass."""

        self.eval = {}  # accumulated evaluation results
        self._gts = defaultdict(list)  # gt for evaluation
        self._preds = defaultdict(list)  # pred for evaluation
        self.params = Omni3DParams()  # parameters
        self._paramsEval = {}  # parameters for evaluation
        self.stats = []  # result summarization
        self.ious = {}  # ious between all gts and dts
        self.evals_per_cat_area = None
        self.results_analysis = OrderedDict()
        self.results_cat = OrderedDict()

        indices: Index = targets["index"]
        gt_primitive_vectors = targets["primitive_vector"]
        pred_primitive_vectors = predictions["primitive_vector"]

        self.prepare(gt_primitive_vectors, pred_primitive_vectors, indices)

        self.evaluate()

        self.accumulate()

        results = self.summarize()

        return results

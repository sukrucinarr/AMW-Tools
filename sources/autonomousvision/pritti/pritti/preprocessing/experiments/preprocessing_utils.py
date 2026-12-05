from typing import List


def get_outlier_object_ids(sequence: str) -> List[int]:
    if sequence == "2013_05_28_drive_0000_sync":
        outlier_ids = [
            214,
            231,
            3989,
            8608,
            1262,
            13334,
            13713,
            13325,
            13349,
            13368,
            16683,
        ]  # added 214
    elif sequence == "2013_05_28_drive_0002_sync":
        outlier_ids = [6814, 19183, 14095]
    elif sequence == "2013_05_28_drive_0003_sync":
        outlier_ids = [262, 632, 861, 1193]
    elif sequence == "2013_05_28_drive_0004_sync":
        outlier_ids = [
            6399,
            9310,
            8932,
            10928,
            12891,
            12664,
            15197,
            8971,
            15762,
            6401,
        ]  # added 6399
    elif sequence == "2013_05_28_drive_0005_sync":
        outlier_ids = [26, 6896]
    elif sequence == "2013_05_28_drive_0006_sync":
        outlier_ids = [556, 10334, 13736]
    elif sequence == "2013_05_28_drive_0007_sync":
        outlier_ids = [756, 2714]
    elif sequence == "2013_05_28_drive_0009_sync":
        outlier_ids = [
            363,
            4060,
            4841,
            11719,
            379,
            1736,
            6703,
            9756,
            22926,
            10810,
            6021,
            14410,
            18795,
            18813,
            24611,
            10702,
            19393,
        ]
    elif sequence == "2013_05_28_drive_0010_sync":
        outlier_ids = [2027, 2029, 2039, 2317, 3976, 3982, 3377, 3985, 4359, 4384, 4397]
    else:
        raise Exception("Unknown sequence {}".format(sequence))
    return outlier_ids

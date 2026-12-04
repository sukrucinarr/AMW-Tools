import re

def format_reward(predict_str: str) -> float:
    # 提取<|im_start|>assistant 与 <|im_end|>之间的内容
    complemented_str = "<|im_start|>assistant" + predict_str
    assistant_contents = re.findall(r"<\|im_start\|>assistant(.*?)<\|im_end\|>", complemented_str, re.DOTALL)
    if not assistant_contents:
        return 0.0
    # valid_block_pattern = re.compile(r"<think>.*?</think>\s*(?:<answer>.*?</answer>|<tool_call>.*?</tool_call>)", re.DOTALL)
    valid_block_pattern = re.compile(
        r"^\s*<think>(?:(?!</?think>).)*</think>\s*(?:<answer>(?:(?!</?answer>).)*</answer>|<tool_call>(?:(?!</?tool_call>).)*</tool_call>)\s*$", 
        re.DOTALL
    )
    for content in assistant_contents:
        content = content.strip()
        match = re.fullmatch(valid_block_pattern, content)
        if not match:
            return 0.0
    return 1.0

def accuracy_reward(predict_str: str, ground_truth: str) -> float:
    answer_text = predict_str.split("<answer>")[-1].split("</answer>")[0].strip()
    return 1.0 if answer_text == ground_truth else 0.0


def compute_score(predict_str: str, ground_truth: str, extra_info=None):
    # final_score = -1.0
    # if "<|vision_start|><|image_pad|>" in predict_str:
    #     fmt_reward = format_reward(predict_str)
    #     acc_reward = accuracy_reward(predict_str, ground_truth)
    #     final_score = 0.2 * fmt_reward + 0.8 * acc_reward
    fmt_reward = format_reward(predict_str)
    acc_reward = accuracy_reward(predict_str, ground_truth)
    final_score = 0.2 * fmt_reward + 0.8 * acc_reward
    return {
        "score": final_score
    }


if __name__ == '__main__':
    predict_str = """<think> The image appears to be a chest radiograph which is a type of medical imaging used to visualize the structures in the thoracic cavity, especially the lungs.</think>
<tool_call>
{"name": "image_zoom_in_tool", "arguments": {"bbox_2d": [200, 110, 821, 843], "label": "lung"}}
</tool_call>
<tool_call>
{"name": "image_zoom_in_tool", "arguments": {"bbox_2d": [200, 110, 821, 843], "label": "lung"}}
</tool_call> <|im_end|>
<|im_start|>user
<tool_response><|vision_start|><|image_pad|><|image_pad|><|image_pad|><|vision_end|>Zoomed in on the region [200, 110, 821, 843].</tool_response><|im_end|>
<|im_start|>assistant
<think>The act of zooming suggests a focused examination of the lungs, which are part of the chest cavity where radiology often highlights structural issues. There was no indication in the original question to suggest a bone, stomach, or bladder should have been examined specifically, though the image does show the anatomy around the lungs.</think>

<answer>C</answer><|im_end|>"""
    ground_truth = "C"
    extra_info = {'answer': 'A', 'id': 0, 'image': '/cpfs/user/honglingyi/DATA/LLM/Vstar/gqa/images/713270.jpg', 'pred_ans': 'The woman is to the right of the man who is holding the camera.', 'question': 'What imaging technique was employed to obtain this picture?'}

    score = compute_score(predict_str, ground_truth, extra_info)
    print(f"Score: {score}")

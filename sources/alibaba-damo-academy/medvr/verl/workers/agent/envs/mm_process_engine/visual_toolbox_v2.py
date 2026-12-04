import numpy as np
import copy
from verl.workers.agent.tool_envs import ToolBase
from typing import Optional, List, Dict, Any
from PIL import Image
import re
import json
from verl.workers.agent.envs.mm_process_engine.prompt import PROMPT
from math import ceil, floor
from qwen_vl_utils import fetch_image
# 临时修复
# ToolBase.registry = {}

class VisualToolBoxV2(ToolBase):
    name = "visual_toolbox_v2"
    # user_prompt = "Let's think step by step, call **image_zoom_in_tool** if needed, then answer."
    # user_prompt = "Reason with the visual information step by step within <think></think> tags. Then decide whether to call **image_zoom_in_tool** within <tool_call></tool_call> OR provide your **final answer** within <answer></answer>."

    MIN_DIMENSION = 28
    ZOOM_IN_FAILURE_REWARD = 0.0
    SUCCESS_PROMPT = "Here is the cropped image. Please verify if the zoomed view captures your intended Region of Interest (ROI). If not, adjust the parameters and call the tool again. If it does, analyze the new visual evidence to refine your hypothesis."
    # SUCCESS_PROMPT = "Here is the cropped image. Continue your reasoning process within <think></think> tags."
    ERROR_PROMPT = "Please analyze the error information and adjust your tool call parameters."

    def __init__(self, _name, _desc, _params, **kwargs):
        super().__init__(
            name=self.name,
        )
        self.chatml_history = []
        self.image = None


    # def extract_answer(self, action_string: str) -> Dict[str, any]:
    #     answer = re.findall(r'<answer>(.*?)</answer>', action_string, re.DOTALL)
    #     return answer[-1] if answer else None

    def extract_answer(self, action_string: str) -> Dict[str, any]:
        # 同时匹配 <answer> 标签和 \boxed{} 格式
        answer_patterns = [
            r'<answer>(.*?)</answer>',
            r'\\boxed\{(.*?)\}'
        ]
        
        for pattern in answer_patterns:
            matches = re.findall(pattern, action_string, re.DOTALL)
            if matches:
                return matches[-1]
        
        return None
        
    def extract_action(self, action_string: str) -> Dict[str, Any]:
        tool_call_match = re.findall(r'<tool_call>(.*?)</tool_call>', action_string, re.DOTALL)
        return tool_call_match[-1] if tool_call_match else None

    def execute(self, action_string: str, **kwargs) -> tuple:
        """
        Execute the tool function based on the action string.
        
        Args:
            action_string: The string containing the tool call in XML tags.
            
        Returns:
            observation: The structured observation with the processed image.
            reward: 0.1 if tool call is successful with correct JSON format, 0 otherwise.
            done: Whether the episode is terminated.
            info: Additional info.
        """
        
        answer = self.extract_answer(action_string)
        action = self.extract_action(action_string)
        if answer or not action:
            return "", 0.0, True, {}
        try:
            tool_call = json.loads(action.strip())  # 或使用 literal_eval
        except Exception as e:
            # error_msg = f"Invalid tool call format: {action.strip()}. Error: {e}"
            error_msg = f"Invalid JSON format in tool call."
            obs = "<|im_end|>\n<|im_start|>user\n<tool_response>" + f"Error: {str(error_msg)}\n" + self.ERROR_PROMPT + "</tool_response><|im_end|>\n<|im_start|>assistant\n"
            info = {"status": "failure", "error": str(e)}
            return obs, self.ZOOM_IN_FAILURE_REWARD, False, {}
        try:
            tool_name = tool_call.get("name")
            args = tool_call.get("arguments", {})

            if not tool_name:
                raise ValueError("Missing 'name' field in tool call.")
            if not args:
                raise ValueError("Missing 'arguments' field in tool call.")
        
            if tool_name == "image_zoom_in_tool":
                bbox_2d = args.get("bbox_2d")
                if not bbox_2d:
                    raise ValueError(f"Missing 'bbox_2d' field in arguments.")
                if not isinstance(bbox_2d, list) or len(bbox_2d) != 4:
                    raise ValueError(
                        f"Invalid bounding box format: {bbox_2d}. "
                        "Expected a list of exactly 4 numeric values: [left, top, right, bottom]."
                    )
                bbox_2d = [round(x) for x in bbox_2d]
                left, top, right, bottom = bbox_2d

                if left < 0 or top < 0 or right > self.width or bottom > self.height:
                    raise ValueError(
                        f"Bounding box {bbox_2d} exceeds image boundaries. "
                        # f"Image size: {self.width}x{self.height}. "
                        f"Valid coordinates must satisfy: 0 <= left < right <= {self.width}, 0 <= top < bottom <= {self.height}."
                    )
                # left = max(0, left)
                # top = max(0, top)
                # right = min(right, self.width)
                # bottom = min(bottom, self.height)

                if left >= right or top >= bottom:
                    raise ValueError(
                        f"Invalid bounding box: {bbox_2d}. "
                        "Coordinates must satisfy: left < right and top < bottom. "
                    )
                height = bottom - top
                width = right - left
                if max(height, width) / min(height, width) > 100:
                    raise ValueError(
                        f"Bounding box {bbox_2d} has extreme aspect ratio (>100). "
                        # "This may lead to unusable crops. Please select a more balanced region. "
                    )
                # if min(height, width) < self.MIN_DIMENSION:
                #     raise ValueError(
                #         f"Bounding box {bbox_2d} is too small. "
                #         f"Minimum dimension allowed: {self.MIN_DIMENSION} pixels. "
                #         # f"Got width={width}, height={height}. Please zoom into a larger region."
                #     )
                # bbox_2d = [left, top, right, bottom]
                current_image = self.image.crop(bbox_2d)
                current_image = fetch_image({"image": current_image})
                # cropped_width, cropped_height = current_image.size
                # ratio = self.MIN_DIMENSION / min(cropped_width, cropped_height)
                # if ratio > 1:
                #     current_image = current_image.resize((int(cropped_width * ratio), int(cropped_height * ratio)), Image.Resampling.LANCZOS)
                
            elif tool_name == "image_rotate_tool":
                # Rotate the image
                angle = args["angle"]
                # img = self.multi_modal_data['image'][0]
                img = self.image
                rotated_img = img.rotate(angle)
                current_image = rotated_img
                
            else:
                raise ValueError(f"Unknown tool name: {tool_name}")
            # Prepare the observation
            # response_text = self.SUCCESS_PROMPT
            response_text = f"Zoom in on the region {bbox_2d}"
            obs = {
                "prompt": "<|im_end|>\n<|im_start|>user\n<tool_response>" +"<image>\n" + response_text + "</tool_response><|im_end|>\n<|im_start|>assistant\n",
                "multi_modal_data": {"image": [current_image]}
            }
            reward = 0.0  # Reward for successful tool call with correct JSON
            done = False
            info = {"status": "success", "tool_used": tool_name}
            if tool_name == "image_zoom_in_tool":
                info["bbox"] = bbox_2d
                info["image_size"] = (self.width, self.height)
            print(f'[DEBUG SUCCESS] SUCCESS ACTION {action_string=}')
            return obs, reward, done, info
        except Exception as e:
            # Return an error observation if something goes wrong
            print(f'[DEBUG ERROR] Execute WRONG - {str(e)} {action_string=}')
            obs = "<|im_end|>\n<|im_start|>user\n<tool_response>" + f"Error: {str(e)}\n" + self.ERROR_PROMPT + "</tool_response><|im_end|>\n<|im_start|>assistant\n"
            reward = self.ZOOM_IN_FAILURE_REWARD  # No reward for failed execution
            done = False
            info = {"status": "failed", "error": str(e)}
            return obs, reward, done, info

    def reset(self, raw_prompt, multi_modal_data, origin_multi_modal_data, **kwargs):
        self.chatml_history = raw_prompt
        # self.multi_modal_data = origin_multi_modal_data
        # assert 'image' in self.multi_modal_data.keys(), f'[ERROR] {origin_multi_modal_data=}'
        assert len(multi_modal_data['image']) > 0, f'[ERROR] {multi_modal_data["image"]=}'
        self.image = fetch_image({"image": multi_modal_data['image'][0]})
        
        self.height = self.image.height
        self.width = self.image.width
    

if __name__ == "__main__":
    # Example usage (for testing)
    tool = VisualToolBoxV2("visual_toolbox", "Tool for image processing", {})

    zoom_in_action = """<tool_call>\n{"name": "image_zoom_in_tool", "arguments": {"bbox_2d": [320, 60, 400, 160], "label": "Abnormal tissue"}}\n</tool_call>"""
    obs, reward, done, info = tool.execute(zoom_in_action)
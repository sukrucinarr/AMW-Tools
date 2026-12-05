# 单张提示词编译

每张独立正文图各保存一份完整提示词。下方是编译框架，不是可以原样提交的空模板。将所有字段填成具体画面，删去不需要的字段，且不把图号或结构类型画成标题。

```text
Create one standalone [RATIO] horizontal Chinese article illustration.

Reference role:
Image 1 is the authoritative recurring snowman master. Other references, if any, are only [EXACT ROLE]. Preserve the master identity, not the original background or pose.

Paragraph meaning (context, not visible text):
[ONE PRECISE CLAIM OR RELATION FROM THE ARTICLE]

Conceptual action:
[WHAT THE SNOWMAN DOES, WHAT CHANGES BECAUSE OF IT, WHY THAT EXPRESSES THE CLAIM]

Composition:
[CONCRETE SPATIAL LAYOUT, ONE OR TWO MAIN OBJECTS, DIRECTION OF MOVEMENT OR FEEDBACK, A CLEAR QUIET WHITE REGION]

Visual treatment:
Pure white background. Sparse black hand-drawn objects with light naturally imperfect pen lines. Preserve the snowman's colored pixel identity exactly; it is the intentional character treatment, not a style applied to the entire scene. Use plenty of negative space, approximately 40–60% canvas occupancy for the subject and at least about 35% white space. No paper texture, gradients, gray floor or global cast shadows. No full-page game scenery, voxel island, poster architecture, generic infographic grid, realistic UI or advertising decoration.

Character identity and action:
[COMPILE THE MASTER-BASED IDENTITY LOCK FROM character-guide.md, ADAPTED TO THIS POSE WITHOUT ALTERING ITS INVARIANTS]

Visible text, exact:
[ONLY SHORT LABELS TO DRAW, OR SAY NO TEXT]
Use readable restrained handwritten Chinese labels; no paragraphs. Do not render the paragraph summary, article title, image number, structure name or technical instruction as text. Preserve user-specified wording.

Accent colors outside the character:
Orange only where a main motion or information path needs emphasis; red for a key problem or result; blue for optional feedback or state. Use only the colors needed. The character retains its own blue hat, orange scarf and other identity colors.

Final constraints:
One illustration, one core idea, character performing the core action. Clear mechanism with a fresh metaphor drawn from this paragraph. No title in the top-left corner, no cover-style headline, no dense explanatory boxes, no extra objects or stray limbs, no watermark. Keep the original article's meaning; do not imply capabilities, measurements or causal conclusions it does not establish.
```

## 修改已有图

先确认这次要改的是文字、角色、构图还是原意，传入编辑目标与角色母版。提示词明确要修改的局部、补回的白底、需要保留的标注和机制；不要因为去标题就重新设计整张图。

多图的独立交付各自生成。一个逻辑变化确需漫画表达时，少量分镜属于同一张图；不把整篇文章的多个主题挤进一张九宫格。

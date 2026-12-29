# Screens (mock v1)

## Story preview (`scene`)

Try a full-page checkout story with sample data and recover from an unavailable preview.

| Kind | Name | Notes |
|---|---|---|
| state | ready | default |
| state | processing |  |
| state | declined |  |
| state | empty |  |
| state | loading |  |
| state | error |  |
| element | Story source and example status (`source`) | MockReviewView |
| element | Full-page story surface (`preview`) | gap |
| element | Sample action in the story (`pay`) | mock-harness #mock-frame |
| element | Proposed component label (`notice`) | gap |
| element | Setup or retry (`recovery`) | Button |
| element | Inspect approval images (`coverage`) | Button |

## Approval images (`images`)

Check the exact states and sizes that sign-off will freeze beside the runnable stories.

| Kind | Name | Notes |
|---|---|---|
| state | ready | default |
| state | empty |  |
| state | loading |  |
| state | error |  |
| element | Story and image coverage (`coverage-list`) | gap |
| element | Inspect a sample image (`inspect`) | gap |
| element | Comparison conditions (`conditions`) | StepFrame |
| element | Recover incomplete captures (`retry`) | Button |
| element | See the example app comparison (`next`) | Button |

## App comparison (`compare`)

Review a visual mismatch in the built app and choose whether to restore the approved look or review a revision.

| Kind | Name | Notes |
|---|---|---|
| state | changed | default |
| state | match |  |
| state | empty |  |
| state | loading |  |
| state | error |  |
| element | Comparison result (`result`) | StepFrame |
| element | Approved versus implemented image (`pair`) | gap |
| element | Resolve a difference (`resolution`) | Button |
| element | Return to the reviewed view (`return`) | Button |

## Gaps

- Story preview / Full-page story surface (`preview`)
- Story preview / Proposed component label (`notice`)
- Approval images / Story and image coverage (`coverage-list`)
- Approval images / Inspect a sample image (`inspect`)
- App comparison / Approved versus implemented image (`pair`)

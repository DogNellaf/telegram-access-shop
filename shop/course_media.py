import re

from django.http import HttpResponse

from . import services
from .courses import COURSES


def lesson_response(request, workspace, order_id, lesson_index, captions=False):
    order = services.paid_order(workspace, order_id)
    course = COURSES.get(order.product_id)
    if not course or not 1 <= lesson_index <= len(course["lessons"]):
        raise services.ShopError("Урок не найден.", 404)
    path = course["lessons"][lesson_index - 1]["file"]
    if captions:
        return HttpResponse(path.with_suffix(".vtt").read_bytes(), content_type="text/vtt; charset=utf-8")
    content = path.read_bytes()
    size = len(content)
    start, end = 0, size - 1
    ranged = request.headers.get("Range")
    if ranged:
        match = re.fullmatch(r"bytes=(\d*)-(\d*)", ranged)
        if not match or not any(match.groups()):
            return HttpResponse(status=416, headers={"Content-Range": f"bytes */{size}"})
        left, right = match.groups()
        if left:
            start = int(left)
            end = min(int(right), size - 1) if right else size - 1
        else:
            start = max(0, size - int(right))
        if start > end or start >= size:
            return HttpResponse(status=416, headers={"Content-Range": f"bytes */{size}"})
    response = HttpResponse(content[start : end + 1], content_type="video/mp4", status=206 if ranged else 200)
    response["Accept-Ranges"] = "bytes"
    response["Content-Length"] = end - start + 1
    if ranged:
        response["Content-Range"] = f"bytes {start}-{end}/{size}"
    return response

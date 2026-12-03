class ResponseHeaders:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        miniapp = "/miniapp/" in request.path
        if not miniapp:
            response["X-Frame-Options"] = "SAMEORIGIN"
        response["X-Content-Type-Options"] = "nosniff"
        response["Referrer-Policy"] = "same-origin"
        policy = "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; media-src 'self' blob:; font-src 'self' data:; frame-ancestors 'self'; base-uri 'self'; form-action 'self'"
        if miniapp:
            policy = policy.replace("script-src 'self'", "script-src 'self' https://telegram.org")
            policy = policy.replace("frame-ancestors 'self'", "frame-ancestors 'self' https://web.telegram.org")
            response["Referrer-Policy"] = "no-referrer"
        response["Content-Security-Policy"] = policy
        if "/assets/" not in request.path:
            response["Cache-Control"] = "no-store"
        return response

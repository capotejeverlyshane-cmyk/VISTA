import json
import os
from functools import lru_cache

from fastapi import HTTPException


@lru_cache(maxsize=1)
def firebase_app():
    import firebase_admin
    try:
        return firebase_admin.get_app()
    except ValueError:
        project = os.getenv("FIREBASE_PROJECT_ID", "vista-845b5")
        settings = os.getenv("FIREBASE_SERVICE_ACCOUNT_JSON")
        credential = None
        if settings:
            from firebase_admin import credentials
            config = json.loads(settings)
            if config.get("type") != "service_account" or config.get("project_id") != project:
                raise ValueError("Firebase service account does not match the configured project.")
            credential = credentials.Certificate(config)
        return firebase_admin.initialize_app(credential, options={"projectId": project})


def citizen_claims(request, required=True):
    header = request.headers.get("Authorization", "")
    if not header and not required:
        return {}
    if not header.startswith("Bearer "):
        raise HTTPException(401, "Sign in to continue.")
    from firebase_admin import auth
    try:
        return auth.verify_id_token(header[7:], app=firebase_app())
    except (ValueError, auth.InvalidIdTokenError):
        raise HTTPException(401, "Your session expired. Sign in again.")

"""Blueprint chat (sisi pelanggan). Percakapan admin ada di blueprint admin. Prefix: /api/chat."""
from flask import request

from ..blueprint_api import BlueprintApi, ok
from ..schemas import ChatIn, badan
from ..services.chat import ChatService
from ..services.keamanan import wajib

chat_bp = BlueprintApi('chat', __name__)
pelanggan = wajib('customer')


@chat_bp.get('', tags=['Chat'])
@pelanggan
def chat_saya(u):
    return ok(ChatService().saya(u, request.args))


@chat_bp.get('/belum', tags=['Chat'])
@pelanggan
def chat_belum_saya(u):
    return ok(ChatService().belum_saya(u))


@chat_bp.post('', status_code=201, tags=['Chat'])
@pelanggan
def chat_kirim(u):
    return ok(ChatService().kirim(u, badan(ChatIn)))

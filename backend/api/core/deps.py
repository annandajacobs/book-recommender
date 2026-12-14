from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from api.core.security import decode_acess_token
from api.database.session import get_db
from api.models.user import User

# HTTPBearer em vez de OAuth2PasswordBearer: o login recebe JSON, não o form
# do fluxo "password" do OAuth2. No Swagger, basta colar o token em "Authorize".
# auto_error=False para responder sempre 401 (e não 403) quando o header falta.
bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    credentials_error = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Não foi possível validar as credenciais",
        headers={"WWW-Authenticate": "Bearer"},
    )

    if credentials is None:
        raise credentials_error

    email = decode_acess_token(credentials.credentials)
    if email is None:
        raise credentials_error

    user = db.query(User).filter(User.email == email).first()
    if user is None:
        raise credentials_error
    return user

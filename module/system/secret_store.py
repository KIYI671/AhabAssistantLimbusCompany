import base64

from utils.os_flags import IS_MAC, IS_WINDOWS

if IS_WINDOWS:
    import win32crypt
elif IS_MAC:
    import Security

_KEYCHAIN_PREFIX = "keychain:"
_KEYCHAIN_SERVICE = "AhabAssistantLimbusCompany"


def encrypt_string(text: str, entropy: bytes = b"AALC") -> str:
    """
    加密字符串，返回写进配置文件的值。

    Windows 用当前用户凭据 (DPAPI) 加密；macOS 把明文存进登录钥匙串，以 `entropy` 为条目名，配置里只记条目名。
    """

    if not text:
        return ""

    if IS_MAC:
        return _keychain_store(text, entropy.decode("utf-8"))

    # 转换为字节
    data = text.encode("utf-8")

    # 加密数据（只能由同一用户在同一机器上解密）
    encrypted_data = win32crypt.CryptProtectData(
        data,
        None,  # 描述字符串（可选）
        entropy,  # 额外熵值（增强安全性）
        None,  # 保留
        None,  # 提示信息
        0,  # 默认标志：CRYPTPROTECT_UI_FORBIDDEN
    )
    # 返回Base64编码的加密结果
    return base64.b64encode(encrypted_data).decode("utf-8")


def decrypt_string(encrypted_b64: str, entropy: bytes = b"AALC") -> str:
    """还原 `encrypt_string()` 的返回值；无法解密的值（例如早期直接保存的明文）原样返回。"""
    if not encrypted_b64:
        return ""

    if encrypted_b64.startswith(_KEYCHAIN_PREFIX):
        return _keychain_load(encrypted_b64.removeprefix(_KEYCHAIN_PREFIX)) if IS_MAC else ""
    if IS_MAC:
        return encrypted_b64

    if len(encrypted_b64) % 4 != 0:
        return encrypted_b64
    try:
        # 解码Base64
        encrypted_data = base64.b64decode(encrypted_b64)

        # 解密数据
        decrypted_data = win32crypt.CryptUnprotectData(
            encrypted_data,
            entropy,  # 必须与加密时相同的熵值
            None,  # 保留
            None,  # 提示信息
            0,  # 默认标志
        )
    except Exception:
        return encrypted_b64
    # 返回原始字符串
    return decrypted_data[1].decode("utf-8")


def _keychain_query(account: str) -> dict:
    return {
        Security.kSecClass: Security.kSecClassGenericPassword,
        Security.kSecAttrService: _KEYCHAIN_SERVICE,
        Security.kSecAttrAccount: account,
    }


def _keychain_store(text: str, account: str) -> str:
    query = _keychain_query(account)
    secret = {Security.kSecValueData: text.encode("utf-8")}
    status = Security.SecItemUpdate(query, secret)
    if status == Security.errSecItemNotFound:
        status, _ = Security.SecItemAdd({**query, **secret}, None)
    if status != Security.errSecSuccess:
        raise OSError(f"写入钥匙串失败 (OSStatus {status})")
    return _KEYCHAIN_PREFIX + account


def _keychain_load(account: str) -> str:
    query = {
        **_keychain_query(account),
        Security.kSecReturnData: True,
        Security.kSecMatchLimit: Security.kSecMatchLimitOne,
    }
    status, data = Security.SecItemCopyMatching(query, None)
    if status != Security.errSecSuccess or data is None:
        return ""
    return bytes(data).decode("utf-8")

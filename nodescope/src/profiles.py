"""Read v2rayN v4 records without persisting credentials or creating a direct route."""
import hashlib
import json
import sqlite3
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class Profile:
    id: str
    name: str = field(repr=False)
    group: str = field(repr=False)
    protocol: str
    fingerprint: str
    group_enabled: bool
    error: str
    outbound: dict | None = field(repr=False)
    server: str = field(repr=False)
    port: int = field(repr=False)
    delay: int | None = None


_TYPES = {1: 'VMess', 3: 'Shadowsocks', 5: 'VLESS', 6: 'Trojan', 7: 'Hysteria2', 101: '策略组'}


class Unsupported(ValueError):
    """Messages are constants. Never echo database values or parsing exceptions."""


def _extra(raw, allowed):
    values = json.loads(raw or '{}')
    if not isinstance(values, dict) or any(v and k not in allowed for k, v in values.items()):
        raise Unsupported('不支持的扩展配置')
    return values


def _hy2(stream, proto, password, defaults):
    up = int(proto.get('UpMbps') or defaults.get('UpMbps', 100))
    down = int(proto.get('DownMbps') or defaults.get('DownMbps', 100))
    quic = {'congestion': 'brutal' if max(up, down) > 0 else 'bbr'}
    if up > 0:
        quic['brutalUp'] = f'{up}mbps'
    if down > 0:
        quic['brutalDown'] = f'{down}mbps'
    ports = proto.get('Ports')
    if ports and any(c in ports for c in ':-,'):
        interval = int(proto.get('HopInterval') or defaults.get('HopInterval', 30))
        quic['udpHop'] = {'ports': ports.replace(':', '-'), 'interval': str(interval if interval >= 5 else 30)}
    stream.update(network='hysteria', hysteriaSettings={'version': 2, 'auth': password},
                  finalmask={'quicParams': quic})


def _outbound(row, protocol, port, basic, hysteria):
    if protocol == '未知':
        raise Unsupported('不支持的协议')
    if row['ConfigVersion'] != 4:
        raise Unsupported('不支持的节点数据版本')
    if any(row.get(k) for k in ('PreSocksPort', 'PrevProfile', 'NextProfile', 'group_port')):
        raise Unsupported('不支持链式代理')
    if any(row.get(k) for k in ('Cert', 'Finalmask', 'Extra', 'MuxEnabled', 'Ports')):
        raise Unsupported('不支持的证书、分片、多路复用或端口配置')
    address, password = row['Address'], row['Password']
    if not address or not password or not 1 <= port <= 65535:
        raise Unsupported('节点地址、端口或认证信息无效')
    settings = dict(address=address, port=port)
    network = row['Network'] or 'raw'
    security = row['StreamSecurity'] or 'none'
    stream = dict(network=network, security=security)
    trans = _extra(row['TransportExtra'], {'Host', 'Path', 'RawHeaderType'})
    host, path = trans.get('Host') or '', trans.get('Path') or '/'
    header = trans.get('RawHeaderType') or 'none'
    if security == 'tls':
        # v2rayN 7.25.6 V2rayOutboundService deliberately omits legacy AllowInsecure.
        tls = {}
        for key, val in [('serverName', row.get('Sni') or host.split(',')[0]),
                         ('fingerprint', row.get('Fingerprint') or basic.get('DefFingerprint')),
                         ('pinnedPeerCertSha256', row.get('CertSha')),
                         ('verifyPeerCertByName', row.get('VerifyPeerCertByName'))]:
            if val:
                tls[key] = val
        if row.get('Alpn'):
            tls['alpn'] = [s.strip() for s in row['Alpn'].split(',')]
        if row.get('EchConfigList'):
            tls.update(echConfigList=row['EchConfigList'], echForceQuery='full')
        stream['tlsSettings'] = tls
    elif security != 'none' or protocol == 'Hysteria2':
        raise Unsupported('不支持此传输安全配置')

    agent = basic.get('DefUserAgent') or ''
    if network == 'ws' and header == 'none':
        ws = {'path': path}
        if host:
            ws['host'] = host
        if agent:
            ws['headers'] = {'User-Agent': agent}
        stream['wsSettings'] = ws
    elif network in ('raw', 'tcp') and header in ('none', 'http'):
        if header == 'http':
            headers = {'Host': host.split(','), 'User-Agent': [agent],
                       'Accept-Encoding': ['gzip, deflate'], 'Connection': ['keep-alive'],
                       'Pragma': 'no-cache'}
            request = dict(version='1.1', method='GET', path=path.split(','), headers=headers)
            stream['rawSettings'] = {'header': {'type': 'http', 'request': request}}
    else:
        raise Unsupported('不支持的网络传输或伪装')

    raw = row['ProtoExtra']
    if protocol == 'VMess':
        proto = _extra(raw, {'AlterId', 'VmessSecurity'})
        settings.update(id=password, alterId=int(proto.get('AlterId') or 0),
                        security=proto.get('VmessSecurity') or 'auto')
    elif protocol == 'VLESS':
        proto = _extra(raw, {'VlessEncryption', 'Flow'})
        settings.update(id=password, encryption=proto.get('VlessEncryption') or 'none')
        if security == 'none' and settings['encryption'] == 'none':
            raise Unsupported('不支持明文 VLESS（本机 Xray 禁止公网明文连接）')
        if proto.get('Flow'):
            settings['flow'] = proto['Flow']
    elif protocol == 'Shadowsocks':
        proto = _extra(raw, {'SsMethod', 'Uot'})
        if not proto.get('SsMethod'):
            raise Unsupported('缺少加密方式')
        settings.update(method=proto['SsMethod'], password=password, ota=False, level=1)
        if proto.get('Uot'):
            settings['uot'] = True
    elif protocol == 'Trojan':
        _extra(raw, set())
        settings.update(password=password, ota=False, level=1)
    else:
        proto = _extra(raw, {'Ports', 'HopInterval', 'UpMbps', 'DownMbps'})
        if network != 'raw' or header != 'none':
            raise Unsupported('不支持此 Hysteria2 传输')
        settings.update(version=2)
        _hy2(stream, proto, password, hysteria)
    return dict(tag='proxy', protocol='hysteria' if protocol == 'Hysteria2' else protocol.lower(),
                settings=settings, streamSettings=stream)


def read_profiles(root: Path) -> list[Profile]:
    folder = root / 'guiConfigs'
    config_path = folder / 'guiNConfig.json'
    config = json.loads(config_path.read_text(encoding='utf-8-sig')) if config_path.exists() else {}
    basic, hysteria = config.get('CoreBasicItem') or {}, config.get('HysteriaItem') or {}
    uri = (folder / 'guiNDB.db').resolve().as_uri() + '?mode=ro'
    with closing(sqlite3.connect(uri, uri=True, timeout=2)) as db:
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA query_only=ON')
        db.execute('BEGIN')
        rows = db.execute("""SELECT p.*, s.Remarks AS grp, s.Enabled AS enabled,
                            s.PrevProfile, s.NextProfile, s.PreSocksPort AS group_port
                            FROM ProfileItem p LEFT JOIN SubItem s ON p.Subid=s.Id
                            ORDER BY s.Sort, p.rowid""").fetchall()
        # Keep mutable measurements out of the exact row used for cache identity.
        delays = {}
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='ProfileExItem'").fetchone():
            for index, delay in db.execute("SELECT IndexId, Delay FROM ProfileExItem"):
                if isinstance(delay, int) and delay != 0:
                    delays[str(index)] = delay
    result = []
    for record in rows:
        row = dict(record)
        protocol = _TYPES.get(row['ConfigType'], '未知')
        port, outbound, error = 0, None, ''
        try:
            if protocol == '策略组':
                raise Unsupported('策略组由 v2rayN 管理，请检测各成员节点。')
            port = int(row['Port'])
            outbound = _outbound(row, protocol, port, basic, hysteria)
        except Unsupported as exc:
            error = str(exc)
        except (TypeError, ValueError, KeyError, AttributeError, OverflowError, RecursionError):
            error = '节点配置格式错误'
        data = json.dumps([row, outbound], sort_keys=True, default=str).encode()
        fingerprint = hashlib.sha256(data).hexdigest()
        result.append(Profile(str(row['IndexId']), row['Remarks'] or '', row['grp'] or '未分组',
                              protocol, fingerprint, row['enabled'] != 0, error, outbound,
                              row['Address'] or '', port, delays.get(str(row['IndexId']))))
    return result

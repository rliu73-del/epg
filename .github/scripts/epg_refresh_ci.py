# -*- coding: utf-8 -*-
"""EPG 自动刷新（GitHub Actions 版）：
下载源站 EPG → 按 tvg-id 对齐 → 生成 epg-tv.xml.gz（写回仓库根目录）。
"""
import gzip, io, os, re, ssl, time, traceback
import urllib.request
from datetime import datetime, timedelta
from collections import defaultdict
from zoneinfo import ZoneInfo
from lxml import etree

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
SRC_URL = 'http://epg.808993.xyz/t.xml.gz'
SRC_FILE = '/tmp/epg-src.xml.gz'
OUT_GZ = os.path.join(ROOT, 'epg-tv.xml.gz')
IDS = os.path.join(HERE, 'tvg_ids.txt')

ctx = ssl.create_default_context()
ctx.check_hostname = False
ctx.verify_mode = ssl.CERT_NONE
opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=ctx))
UA = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36'}


def main():
    t0 = time.time()
    print('download', SRC_URL)
    r = opener.open(urllib.request.Request(SRC_URL, headers=UA), timeout=180)
    data = r.read()
    open(SRC_FILE, 'wb').write(data)
    print('source bytes', len(data))

    our_ids = set(x.strip() for x in io.open(IDS, encoding='utf-8') if x.strip())
    print('tvg ids', len(our_ids))

    epg_chans = []
    progs = defaultdict(list)
    with gzip.open(SRC_FILE, 'rb') as f:
        for ev, el in etree.iterparse(f, events=('end',), huge_tree=True):
            if el.tag == 'channel':
                epg_chans.append((el.get('id'), [d.text for d in el.findall('display-name') if d.text]))
                el.clear()
            elif el.tag == 'programme':
                ti = el.find('title')
                de = el.find('desc')
                progs[el.get('channel')].append((el.get('start', ''), el.get('stop', ''),
                    (ti.text if ti is not None else '') or '',
                    (de.text if de is not None else '') or ''))
                el.clear()

    by_id = defaultdict(list)
    for eid, dns in epg_chans:
        by_id[eid].append(dns)

    def nz(s):
        return re.sub(r'[\s\-_·（）()]+', '', (s or '')).upper()

    mapped = {}
    for t in our_ids:
        if t in by_id:
            mapped[t] = t
            continue
        hit = None
        for eid, dns in epg_chans:
            if any(nz(d) == nz(t) for d in dns):
                hit = eid
                break
        if hit:
            mapped[t] = hit
            continue
        nt = nz(t)
        for eid, dns in epg_chans:
            if any(nz(d).startswith(nt) or nt.startswith(nz(d)) for d in dns):
                mapped[t] = eid
                break
    print('mapped', len(mapped))

    tz = ZoneInfo('Asia/Shanghai')
    day0 = datetime.now(tz).strftime('%Y%m%d')
    dayN = (datetime.now(tz) + timedelta(days=8)).strftime('%Y%m%d')
    root = etree.Element('tv', {'generator-info-name': 'dsh-epg'})
    nch = npr = 0
    for tid, eid in mapped.items():
        lst = [p for p in progs.get(eid, []) if p[0] and day0 <= p[0][:8] < dayN]
        if not lst:
            continue
        ch = etree.SubElement(root, 'channel', {'id': tid})
        etree.SubElement(ch, 'display-name').text = tid
        nch += 1
        for s, e, ti, de in lst:
            pe = etree.SubElement(root, 'programme', {'channel': tid, 'start': s, 'stop': e})
            etree.SubElement(pe, 'title').text = ti[:120]
            etree.SubElement(pe, 'desc').text = de[:200]
            npr += 1
    xml = etree.tostring(root, xml_declaration=True, encoding='UTF-8')
    with gzip.open(OUT_GZ, 'wb', compresslevel=6) as g:
        g.write(xml)
    print('generated: %d channels / %d programmes / %d bytes (window %s~%s)' % (nch, npr, os.path.getsize(OUT_GZ), day0, dayN))


if __name__ == '__main__':
    try:
        main()
    except Exception:
        traceback.print_exc()
        raise

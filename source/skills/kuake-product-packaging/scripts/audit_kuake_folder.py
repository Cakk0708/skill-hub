"""夸克网盘多品类目录只读体检与标准商品导入包（goofish-product-import/v1）自动校验 CLI。"""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import os
from pathlib import Path
import re
import sys
import zipfile


def _locate_backend_dir(explicit_dir: str | None) -> Path:
    """
    自动定位 Django 后端 `backend/server` 目录，支持显式传参或从当前工作目录向上探测。

    params:
        explicit_dir: 命令行传入的后端目录路径（可选）
    return: 解析后的 backend/server Path 对象
    """
    if explicit_dir:
        candidate = Path(explicit_dir).expanduser().resolve()
        if (candidate / 'manage.py').exists():
            return candidate
        raise FileNotFoundError(f'指定的 --backend-dir 中未找到 manage.py：{candidate}')

    cwd = Path.cwd().resolve()
    search_candidates = [
        cwd,
        cwd / 'backend' / 'server',
        cwd.parent / 'backend' / 'server',
        cwd.parent.parent / 'backend' / 'server',
    ]
    for candidate in search_candidates:
        if (candidate / 'manage.py').exists():
            return candidate

    raise FileNotFoundError(
        '未能自动定位 Django 后端目录（manage.py），请在项目根目录或 backend/server 下执行，'
        '或通过 --backend-dir 显式指定路径。'
    )


def _setup_django(backend_dir: Path, *, migrate_memory_db: bool = False) -> None:
    """
    初始化 Django 运行环境，必要时为内存测试库执行迁移以支持完整导入校验。

    params:
        backend_dir: backend/server 绝对路径
        migrate_memory_db: 是否执行一次静默迁移（校验导入包时需建表查询）
    return: None
    """
    backend_str = str(backend_dir)
    if backend_str not in sys.path:
        sys.path.insert(0, backend_str)
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.test_settings')

    import django
    from django.core.management import call_command

    django.setup()
    if migrate_memory_db:
        call_command('migrate', verbosity=0)


def _run_scan_short_drama(args: argparse.Namespace) -> int:
    """
    短剧/影视模式：只读并发扫描夸克父目录并按标准清洗规则执行内存推演，打印完整体检摘要。

    params:
        args: argparse 解析后的命令行参数
    return: 进程退出码（0 表示成功，非 0 表示扫描失败）
    """
    from utils.kuake import extract_file_list
    from apps.BDM.kuake.parser import aggregate_drama_folders
    from apps.BDM.kuake.services import _fetch_single_folder_parsed, create_kuake_service

    kuake = create_kuake_service()
    parent_resp = kuake.list_all_files(pdir_fid=args.parent_fid, size=100, max_pages=20)
    if not parent_resp.ok:
        print(f'[ERROR] 扫描父目录 {args.parent_fid} 失败：{parent_resp.message or parent_resp.code}', file=sys.stderr)
        return 2

    child_dirs = [
        (str(item.get('fid') or '').strip(), str(item.get('file_name') or '').strip())
        for item in extract_file_list(parent_resp)
        if item.get('dir') and item.get('fid')
    ]
    if args.limit and args.limit > 0:
        child_dirs = child_dirs[:args.limit]

    print(f'[short_drama] 发现子目录 {len(child_dirs)} 个，开始只读并发体检（workers={args.workers}）...')
    scan_errors: list[dict] = []
    ordered_slots: list[dict | None] = [None] * len(child_dirs)
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        future_map = {
            pool.submit(
                _fetch_single_folder_parsed,
                kuake,
                dir_fid=fid,
                dir_name=name,
                parent_fid=args.parent_fid,
            ): (idx, fid, name)
            for idx, (fid, name) in enumerate(child_dirs)
        }
        done = 0
        for future in as_completed(future_map):
            idx, fid, name = future_map[future]
            done += 1
            if done % 30 == 0 or done == len(child_dirs):
                print(f'  [进度] {done}/{len(child_dirs)}')
            try:
                ordered_slots[idx] = future.result()
            except Exception as exc:
                scan_errors.append({'dirFid': fid, 'dirName': name, 'error': str(exc)})

    records = [rec for rec in ordered_slots if rec is not None]
    format_counter = Counter(rec.get('formatType') or 'unknown' for rec in records)
    missing_cover = [rec for rec in records if not rec.get('coverFile')]
    missing_intro = [
        rec for rec in records
        if rec.get('descriptionSource') in ('conceived', 'generated_fallback', '')
    ]
    missing_preview = [rec for rec in records if not rec.get('previewEpisode')]

    aggregated = aggregate_drama_folders(
        records,
        drop_unfinished=True,
        drop_episode_mismatch=True,
        skip_duplicates=True,
        merge_multi_season=True,
    )
    summary = aggregated.get('summary') or {}
    multi_items = [it for it in (aggregated.get('items') or []) if it.get('isMultiSeason')]

    print('\n=== 夸克短剧目录只读体检报告 ===')
    print(f'父目录 FID：{args.parent_fid}')
    print(f'子目录总数：{len(child_dirs)}（成功解析 {len(records)}，拉取失败 {len(scan_errors)}）')
    print(f'格式分布：{dict(format_counter)}')
    print(f'缺封面目录：{len(missing_cover)} 个 | 缺原生简介目录：{len(missing_intro)} 个 | 缺试看第1集：{len(missing_preview)} 个')
    print(
        f'预计有效完整商品：{summary.get("keptProductCount", 0)} 个'
        f'（多季合并 {summary.get("mergedSeriesCount", 0)} 组，'
        f'重复略过 {summary.get("skippedDuplicateCount", 0)} 个，'
        f'校验放弃 {summary.get("droppedCount", 0)} 个'
        f'[未完结 {summary.get("droppedUnfinishedCount", 0)} / 集数不符 {summary.get("droppedEpisodeMismatchCount", 0)}]）'
    )

    if missing_cover:
        print('\n--- 缺少封面目录 ---')
        for rec in missing_cover:
            print(f'  - {rec.get("dirName")} ({rec.get("dirFid")})')

    if missing_intro:
        print('\n--- 缺少原生简介目录（需构思确认）---')
        for rec in missing_intro:
            print(f'  - {rec.get("dirName")} ({rec.get("dirFid")}) [当前来源={rec.get("descriptionSource")}]')

    if multi_items:
        print('\n--- 多季合并分组 ---')
        for it in multi_items:
            print(f'  - {it.get("seriesTitle")}：{it.get("seasonCount")} 季 / 共 {it.get("episodeCount")} 集')

    if aggregated.get('skippedItems'):
        print('\n--- 重复剧目略过 ---')
        for s in aggregated['skippedItems']:
            print(f'  - {s.get("dirName")} ({s.get("dirFid")})：{s.get("reason")}')

    if aggregated.get('droppedItems'):
        print('\n--- 校验放弃（未完结 / 集数不一致）---')
        for d in aggregated['droppedItems']:
            print(f'  - [{d.get("reasonCode")}] {d.get("dirName")} ({d.get("dirFid")})：{d.get("reason")}')

    if scan_errors:
        print('\n--- 拉取异常目录 ---')
        for err in scan_errors:
            print(f'  - {err["dirName"]} ({err["dirFid"]})：{err["error"]}')

    if args.json_out:
        out_path = Path(args.json_out).expanduser().resolve()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        report_payload = {
            'mode': 'short_drama',
            'parentFid': args.parent_fid,
            'totalDirs': len(child_dirs),
            'parsedCount': len(records),
            'scanErrors': scan_errors,
            'formatDistribution': dict(format_counter),
            'missingCover': [{'dirFid': r['dirFid'], 'dirName': r['dirName']} for r in missing_cover],
            'missingIntro': [
                {
                    'dirFid': r['dirFid'],
                    'dirName': r['dirName'],
                    'title': r['title'],
                    'descriptionSource': r['descriptionSource'],
                }
                for r in missing_intro
            ],
            'summary': summary,
            'multiSeasonGroups': [
                {
                    'seriesTitle': it.get('seriesTitle'),
                    'seasonCount': it.get('seasonCount'),
                    'episodeCount': it.get('episodeCount'),
                    'seasonDirs': it.get('seasonDirs'),
                }
                for it in multi_items
            ],
            'skippedItems': aggregated.get('skippedItems') or [],
            'droppedItems': aggregated.get('droppedItems') or [],
        }
        out_path.write_text(json.dumps(report_payload, ensure_ascii=False, indent=2), encoding='utf-8')
        print(f'\n体检 JSON 已写入：{out_path}')

    return 1 if scan_errors else 0


def _run_scan_textbook_pdf(args: argparse.Namespace) -> int:
    """
    教材/教辅 PDF 模式：只读两级递归体检，检查平铺目录、空目录、广告文件名、重名冲突与同大小重复副本。

    params:
        args: argparse 解析后的命令行参数
    return: 进程退出码（0 表示成功，非 0 表示扫描失败）
    """
    from utils.kuake import extract_file_list
    from apps.BDM.kuake.services import create_kuake_service
    from apps.BDM.kuake.textbook_parser import AD_FILENAME_PATTERN, strip_pdf_ad_tags

    kuake = create_kuake_service()
    root_resp = kuake.list_all_files(pdir_fid=args.parent_fid, size=100, max_pages=20)
    if not root_resp.ok:
        print(f'[ERROR] 扫描根目录 {args.parent_fid} 失败：{root_resp.message or root_resp.code}', file=sys.stderr)
        return 2

    skip_fids = {str(x).strip() for x in (args.skip_series_fid or []) if str(x).strip()}
    series_dirs = [
        (str(it.get('fid') or '').strip(), str(it.get('file_name') or '').strip())
        for it in extract_file_list(root_resp)
        if it.get('dir') and it.get('fid')
    ]
    if args.limit and args.limit > 0:
        series_dirs = series_dirs[:args.limit]

    print(f'[textbook_pdf] 发现一级系列目录 {len(series_dirs)} 个，开始只读两级并发体检（workers={args.workers}）...')
    scan_errors: list[dict] = []

    def _list_dir(fid: str):
        resp = kuake.list_all_files(pdir_fid=fid, size=100, max_pages=30)
        if not resp.ok:
            raise RuntimeError(f'{resp.code} {resp.message}')
        return extract_file_list(resp)

    series_children: list[list[dict]] = [[] for _ in series_dirs]
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        futs = {pool.submit(_list_dir, fid): (idx, fid, name) for idx, (fid, name) in enumerate(series_dirs)}
        for fut in as_completed(futs):
            idx, fid, name = futs[fut]
            try:
                series_children[idx] = fut.result()
            except Exception as exc:
                scan_errors.append({'dirFid': fid, 'dirName': name, 'error': str(exc)})

    flat_series: list[dict] = []
    skipped_series: list[dict] = []
    grade_jobs: list[tuple[str, str, str, str]] = []
    leaf_file_groups: list[tuple[str, str, list[dict]]] = []

    for (s_fid, s_name), items in zip(series_dirs, series_children):
        if s_fid in skip_fids:
            skipped_series.append({'dirFid': s_fid, 'dirName': s_name})
            continue
        sub_dirs = [it for it in items if it.get('dir') and it.get('fid')]
        direct_files = [it for it in items if not it.get('dir')]
        if not sub_dirs and direct_files:
            flat_series.append({'dirFid': s_fid, 'dirName': s_name, 'fileCount': len(direct_files)})
            leaf_file_groups.append((s_name, s_fid, direct_files))
        else:
            for sd in sub_dirs:
                grade_jobs.append((s_fid, s_name, str(sd['fid']), str(sd.get('file_name') or '')))

    grade_slots: list[tuple[str, str, list[dict]] | None] = [None] * len(grade_jobs)
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        futs = {
            pool.submit(_list_dir, g_fid): (idx, s_name, g_fid, g_name)
            for idx, (_, s_name, g_fid, g_name) in enumerate(grade_jobs)
        }
        for fut in as_completed(futs):
            idx, s_name, g_fid, g_name = futs[fut]
            try:
                grade_slots[idx] = (f'{s_name} / {g_name}', g_fid, fut.result())
            except Exception as exc:
                scan_errors.append({'dirFid': g_fid, 'dirName': f'{s_name} / {g_name}', 'error': str(exc)})

    for slot in grade_slots:
        if slot is not None:
            leaf_file_groups.append(slot)

    ext_counter = Counter()
    ad_token_counter = Counter()
    empty_dirs: list[dict] = []
    rename_needed_count = 0
    rename_collisions: list[dict] = []
    dup_copy_candidates: list[dict] = []
    tiny_files: list[dict] = []
    total_files = 0
    total_bytes = 0
    non_empty_grade_dirs = 0

    for label, dfid, items in leaf_file_groups:
        files = [it for it in items if not it.get('dir')]
        if not files:
            empty_dirs.append({'dirFid': dfid, 'dirName': label})
            continue
        if ' / ' in label:
            non_empty_grade_dirs += 1

        cleaned_map: dict[str, list[str]] = defaultdict(list)
        size_map: dict[int, list[dict]] = defaultdict(list)
        for f in files:
            total_files += 1
            fname = str(f.get('file_name') or '')
            fsize = int(f.get('size') or 0)
            total_bytes += fsize
            ext = Path(fname).suffix.lower() or '<noext>'
            ext_counter[ext] += 1
            if fsize < 100 * 1024:
                tiny_files.append({'dirName': label, 'fileName': fname, 'size': fsize, 'fid': str(f.get('fid') or '')})
            for tok in AD_FILENAME_PATTERN.findall(fname):
                ad_token_counter[tok] += 1
            cleaned = strip_pdf_ad_tags(fname)
            if cleaned != fname:
                rename_needed_count += 1
            cleaned_map[cleaned].append(fname)
            size_map[fsize].append({'fileName': fname, 'fid': str(f.get('fid') or ''), 'size': fsize})

        for cname, olds in cleaned_map.items():
            if len(olds) > 1:
                rename_collisions.append({'dirName': label, 'cleanedName': cname, 'originals': olds})
        for fsize, group in size_map.items():
            if len(group) > 1 and any(re.search(r'\(\d+\)|（\d+）|副本', g['fileName']) for g in group):
                dup_copy_candidates.append({'dirName': label, 'size': fsize, 'files': group})

    print('\n=== 夸克教材 PDF 目录只读体检报告 ===')
    print(f'根目录 FID：{args.parent_fid}')
    print(f'一级系列目录：{len(series_dirs)} 个（指定略过 {len(skipped_series)} 个，平铺无年级子目录 {len(flat_series)} 个）')
    print(f'二级年级目录：{len(grade_jobs)} 个（非空有效 {non_empty_grade_dirs} 个，空目录 {len(empty_dirs)} 个，拉取失败 {len(scan_errors)} 个）')
    print(f'总文件数：{total_files} 个（{total_bytes / (1024 ** 3):.2f} GB），扩展名分布：{dict(ext_counter)}')
    print(
        f'待清洗广告文件名：{rename_needed_count} 个 | 清洗重名冲突：{len(rename_collisions)} 处 | '
        f'疑似重复副本：{len(dup_copy_candidates)} 组 | 极小文件(<100KB)：{len(tiny_files)} 个'
    )

    if ad_token_counter:
        print('\n--- 广告标记分布 ---')
        for tok, cnt in ad_token_counter.most_common(20):
            print(f'  {cnt:4d}x  {tok}')

    if flat_series:
        print('\n--- 平铺系列目录（建议先按年级拆分重建子目录）---')
        for fs in flat_series:
            print(f'  - {fs["dirName"]} ({fs["dirFid"]}): {fs["fileCount"]} 个文件')

    if empty_dirs:
        print('\n--- 空目录清单（打包时自动放弃）---')
        for ed in empty_dirs:
            print(f'  - {ed["dirName"]} ({ed["dirFid"]})')

    if dup_copy_candidates:
        print('\n--- 疑似同大小重复副本 ---')
        for dup in dup_copy_candidates:
            names = ', '.join(f'{x["fileName"]} ({x["fid"]})' for x in dup['files'])
            print(f'  - {dup["dirName"]} [{dup["size"]} bytes]: {names}')

    if rename_collisions:
        print('\n--- [WARN] 清洗后同目录重名冲突 ---')
        for col in rename_collisions:
            print(f'  - {col["dirName"]} -> {col["cleanedName"]}: {col["originals"]}')

    if scan_errors:
        print('\n--- 拉取异常目录 ---')
        for err in scan_errors:
            print(f'  - {err["dirName"]} ({err["dirFid"]})：{err["error"]}')

    if args.json_out:
        out_path = Path(args.json_out).expanduser().resolve()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            'mode': 'textbook_pdf',
            'parentFid': args.parent_fid,
            'seriesCount': len(series_dirs),
            'skippedSeries': skipped_series,
            'flatSeries': flat_series,
            'gradeDirCount': len(grade_jobs),
            'nonEmptyGradeDirs': non_empty_grade_dirs,
            'emptyDirs': empty_dirs,
            'totalFiles': total_files,
            'totalBytes': total_bytes,
            'extDistribution': dict(ext_counter),
            'renameNeededCount': rename_needed_count,
            'adTokens': dict(ad_token_counter),
            'renameCollisions': rename_collisions,
            'dupCopyCandidates': dup_copy_candidates,
            'tinyFiles': tiny_files,
            'scanErrors': scan_errors,
        }
        out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')
        print(f'\n体检 JSON 已写入：{out_path}')

    return 1 if scan_errors else 0


def _run_scan(args: argparse.Namespace) -> int:
    """按 `--mode` 分发执行短剧或教材 PDF 只读体检。"""
    backend_dir = _locate_backend_dir(args.backend_dir)
    _setup_django(backend_dir, migrate_memory_db=False)
    if args.mode == 'textbook_pdf':
        return _run_scan_textbook_pdf(args)
    return _run_scan_short_drama(args)


def _collect_target_zips(bundle_path: Path) -> list[Path]:
    """
    从传入路径收集待校验的 ZIP 或 JSON 导入包列表（支持单文件、batches 目录或产物根目录）。

    params:
        bundle_path: 导出根目录、batches 目录或单个 .zip/.json 文件路径
    return: 排序后的目标文件路径列表
    """
    if bundle_path.is_file():
        return [bundle_path]
    batches_dir = bundle_path / 'batches'
    if batches_dir.is_dir():
        zips = sorted(batches_dir.glob('batch_*.zip'))
        if zips:
            return zips
    zips = sorted(bundle_path.glob('*.zip'))
    if zips:
        return zips
    jsons = sorted(bundle_path.glob('*.json'))
    return jsons


def _read_bundle_payload(file_path: Path) -> tuple[dict, dict[str, bytes]]:
    """
    读取单个 .zip 或 .json 标准导入包，返回文档字典与内嵌图片字节映射。

    params:
        file_path: .zip 或 .json 导入包路径
    return: (标准导入文档字典, {相对路径: bytes})
    """
    if file_path.suffix.lower() == '.json':
        return json.loads(file_path.read_text(encoding='utf-8-sig')), {}

    with zipfile.ZipFile(file_path, 'r') as zf:
        manifest_member = next(
            (m for m in zf.namelist() if m.lstrip('./').endswith('manifest.json') and not m.startswith('__MACOSX')),
            None,
        )
        if manifest_member is None:
            raise ValueError(f'{file_path.name} 中缺少 manifest.json')
        doc = json.loads(zf.read(manifest_member).decode('utf-8-sig'))
        images = {
            m.lstrip('./'): zf.read(m)
            for m in zf.namelist()
            if not m.endswith('/') and not m.startswith('__MACOSX') and m != manifest_member
        }
        return doc, images


def _run_validate(args: argparse.Namespace) -> int:
    """
    使用 Django 内存数据库逐包调用 validate_import_document 校验导入包完整性。

    params:
        args: argparse 解析后的命令行参数
    return: 进程退出码（全部 0 错误且体积合规返回 0，否则返回 1）
    """
    bundle_path = Path(args.bundle_dir).expanduser().resolve()
    if not bundle_path.exists():
        print(f'[ERROR] 路径不存在：{bundle_path}', file=sys.stderr)
        return 2

    targets = _collect_target_zips(bundle_path)
    if not targets:
        print(f'[ERROR] 未在 {bundle_path} 找到可校验的 .zip 或 .json 导入包', file=sys.stderr)
        return 2

    backend_dir = _locate_backend_dir(args.backend_dir)
    _setup_django(backend_dir, migrate_memory_db=True)

    from apps.BDM.goofish.template_import_services import validate_import_document

    total_items = 0
    total_valid = 0
    total_errors = 0
    total_missing_preview = 0
    total_missing_image = 0
    oversize_files: list[str] = []
    max_mb = float(args.max_zip_mb)

    print(f'开始校验 {len(targets)} 个导入包（单包安全上限 {max_mb:.1f} MB）：')
    for target in targets:
        size_mb = target.stat().st_size / (1024 * 1024)
        oversize = size_mb > max_mb
        if oversize:
            oversize_files.append(f'{target.name} ({size_mb:.2f} MB)')

        doc, zip_images = _read_bundle_payload(target)
        res = validate_import_document(doc, zip_images=zip_images)
        summary = res.get('summary') or {}
        items = res.get('items') or []

        batch_total = int(summary.get('totalCount') or 0)
        batch_valid = int(summary.get('validCount') or 0)
        batch_errors = int(summary.get('errorCount') or 0)
        batch_missing_preview = sum(1 for it in items if not it.get('previewEpisodeFid'))
        batch_missing_image = sum(1 for it in items if int(it.get('imageCount') or 0) <= 0)

        total_items += batch_total
        total_valid += batch_valid
        total_errors += batch_errors
        total_missing_preview += batch_missing_preview
        total_missing_image += batch_missing_image

        status_flag = 'OK' if (batch_errors == 0 and batch_missing_preview == 0 and not oversize) else 'FAIL'
        print(
            f'  [{status_flag}] {target.name}: {batch_valid}/{batch_total} valid, '
            f'errors={batch_errors}, missing_preview={batch_missing_preview}, '
            f'missing_image={batch_missing_image}, size={size_mb:.2f} MB'
        )
        if batch_errors > 0:
            for it in items:
                if not it.get('valid'):
                    print(f'         - item#{it.get("index")} {it.get("templateName")}: {it.get("errors")}')

    print('\n=== 导入包全量校验汇总 ===')
    print(
        f'批次总数：{len(targets)} | 商品总数：{total_items} | 通过：{total_valid} | '
        f'错误：{total_errors} | 缺试看/试用文件：{total_missing_preview} | 缺主图：{total_missing_image}'
    )
    if oversize_files:
        print(f'[WARN] 超出单包体积上限（{max_mb:.1f} MB）：{", ".join(oversize_files)}')

    passed = (
        total_errors == 0
        and total_missing_preview == 0
        and total_missing_image == 0
        and not oversize_files
    )
    return 0 if passed else 1


def build_parser() -> argparse.ArgumentParser:
    """
    构造命令行参数解析器，支持 scan（多品类只读体检）与 validate（分批包校验）两个子命令。

    params: 无
    return: 配置完成的 ArgumentParser 实例
    """
    parser = argparse.ArgumentParser(
        description='夸克网盘多品类资源目录只读体检与 goofish-product-import/v1 分批导入包自动校验工具',
    )
    parser.add_argument(
        '--backend-dir',
        default=None,
        help='可选指定 Django backend/server 目录路径（默认自动从当前目录探测）',
    )
    subparsers = parser.add_subparsers(dest='command', required=True)

    scan_parser = subparsers.add_parser('scan', help='只读并发体检夸克父目录并推演清洗/治理结果')
    scan_parser.add_argument(
        '--mode',
        default='short_drama',
        choices=('short_drama', 'textbook_pdf'),
        help='体检模式：short_drama（短剧/影视）或 textbook_pdf（教材/教辅 PDF）',
    )
    scan_parser.add_argument('--parent-fid', required=True, help='夸克父目录 FID')
    scan_parser.add_argument(
        '--skip-series-fid',
        action='append',
        default=[],
        help='教材模式下可选略过的一级系列目录 FID（可重复传入）',
    )
    scan_parser.add_argument('--workers', type=int, default=8, help='并发扫描线程数（默认 8）')
    scan_parser.add_argument('--limit', type=int, default=0, help='可选限制扫描目录数量，0 表示全量')
    scan_parser.add_argument('--json-out', default='', help='可选输出结构化体检报告 JSON 路径')

    val_parser = subparsers.add_parser('validate', help='在内存数据库中全量预检导出的 ZIP/JSON 导入包')
    val_parser.add_argument('--bundle-dir', required=True, help='导出产物目录、batches 目录或单个 ZIP/JSON 文件')
    val_parser.add_argument('--max-zip-mb', type=float, default=45.0, help='单包安全体积上限（MB，默认 45.0）')

    return parser


def main(argv: list[str] | None = None) -> int:
    """
    CLI 主入口，按子命令分发执行并返回退出码。

    params:
        argv: 可选命令行参数列表
    return: 进程退出码
    """
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == 'scan':
        return _run_scan(args)
    if args.command == 'validate':
        return _run_validate(args)
    parser.error(f'未知子命令：{args.command}')
    return 2


if __name__ == '__main__':
    raise SystemExit(main())

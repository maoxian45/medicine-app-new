"""为已有本地数据库补充缺失的两类风险草稿，不覆盖已有条目。"""
import json
from pathlib import Path

from database import init_db
from models.knowledge import KnowledgeEntry
from repositories import knowledge as repo
from services.knowledge import validate


def import_missing_risk_samples():
    path = Path(__file__).resolve().parent / 'sample_data' / 'knowledge_seed.json'
    # 先验证全部待导入样例，再进行数据库操作。
    payloads = []
    for item in json.loads(path.read_text(encoding='utf-8-sig')):
        if item['kind'] in ('food_rule', 'population_rule'):
            payload = KnowledgeEntry(**item).model_dump()
            validate(payload)
            payloads.append(payload)
    init_db()
    repo.initialize()
    existing = {(entry['kind'], entry['name']) for entry in repo.entries(True)}
    results = []
    for payload in payloads:
        key = (payload['kind'], payload['name'])
        if key in existing:
            results.append(('已存在，跳过', payload['name']))
            continue
        repo.save(payload, action='课程风险规则草稿导入', actor='wzy')
        existing.add(key)
        results.append(('已导入草稿', payload['name']))
    return results


if __name__ == '__main__':
    for action, name in import_missing_risk_samples():
        print(f'{action}：{name}')
    print('处理完成。请在管理端核对来源并审核发布。')

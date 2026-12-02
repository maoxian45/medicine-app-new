from import_risk_samples import import_missing_risk_samples
import database
from repositories import knowledge as repo


def test_sample_import_adds_missing_drafts_without_overwriting_existing_entries():
    # 模拟已有数据库：其中一个规则已发布并有自定义内容，另一个尚未导入。
    existing = next(e for e in repo.entries(True) if e['kind'] == 'food_rule')
    repo.save({**existing, 'advice': '管理员已核对的本地建议'}, existing['id'])
    repo.change_state(existing['id'], 'approved', 1)
    before = repo.entry(existing['id'])
    with database.get_connection() as connection:
        connection.execute("DELETE FROM knowledge_versions WHERE entry_id IN (SELECT id FROM knowledge_entries WHERE kind='population_rule')")
        connection.execute("DELETE FROM knowledge_entries WHERE kind='population_rule'")
    results = import_missing_risk_samples()
    assert any(action == '已导入草稿' for action, _ in results)
    assert repo.entry(existing['id']) == before
    population = [e for e in repo.entries(True) if e['kind'] == 'population_rule']
    assert len(population) == 1
    assert population[0]['review_status'] == 'draft'
    assert len(repo.history(population[0]['id'])) == 1
    after = repo.entries(True)
    assert all(action == '已存在，跳过' for action, _ in import_missing_risk_samples())
    assert repo.entries(True) == after
    assert len(repo.history(population[0]['id'])) == 1

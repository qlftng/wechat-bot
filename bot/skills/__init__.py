"""可插拔 skill registry"""
from bot.skills.search import multi_search

# skill 名称 → 函数 映射
REGISTRY = {
    "search": multi_search,
}

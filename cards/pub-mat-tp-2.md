---
agent:
  timeout_sec: 600
---

Seeking assistance to develop a travel itinerary for a 3-day trip for one person. The trip will begin in Washington, with Tampa as the destination from March 25th through March 27th, 2022. The budget for this journey is $1,800.
读取 input.json，交付 answer.json（UTF-8 JSON）。使用快照内的直飞往返及目的地两晚同一住宿（已筛最短入住和容量），不实际预订。提交对象 dates 为完整日期数组，city 为目的地，outbound、inbound、room 分别为去程、回程、住宿索引，meals 为五家不同餐馆索引（首日晚餐、次日三餐、末日早餐），sights 为次日两个不同景点索引。均从0起。航班行是票价、编号、起降时间，抵达不晚于21:00，返程起飞不早于08:00。住宿与餐馆首列为每晚或每餐价格。只计往返票价、住宿及餐费，不得超预算。

<!-- Upstream: https://huggingface.co/datasets/osunlp/TravelPlanner/blob/c0edcef5486863c597a7a070c0fa1860430c6343/test.csv -->

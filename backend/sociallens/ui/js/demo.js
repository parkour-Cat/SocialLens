// Small, fictional digests exercise the same offline endpoints as a user import.
function digest(platform, title, rows) {
  const top_comments = rows.map(([author, text, parent], i) => ({
    ref: "T" + (i + 1), author_ref: "A" + author, text, parent_ref: parent, likes: i === 2 ? null : 36 - i,
  }));
  return { platform, data: {
    post: { title: "示例 · " + title, id: "example-" + platform },
    stats: { fetched: rows.length, reported_total: 128 }, top_comments,
    collect: { status: "done", stopped_by: "limit", limit: rows.length, pages: 2, max_pages: 2 },
  } };
}

export function samplePost() {
  return digest("bilibili", "旅行短片剪辑，从素材到成片", [
    [1, "能出一期调色教程吗？"], [1, "调色时怎么保留皮肤细节？"], [1, "求一份调色步骤表。"],
    [1, "阴天的画面怎么调色？"], [1, "想了解夜景调色。"],
    [2, "怎么把双语字幕导出成 SRT？"], [3, "想知道怎么批量导出字幕。"], [4, "求手机上导出字幕的流程。"],
    [5, "电脑端已经有导出字幕的教程了。"], [6, "电脑端的教程在第二集。", "T6"],
    [7, "转场配合脚步声真的很自然。"], [8, "第一段的环境声很有代入感。"], [9, "最后的海边日落太美了。"],
    [10, "地铁那段声音有点小，求讲讲音量控制。"], [11, "后半段的节奏很喜欢。"], [12, "原来可以先剪声音再剪画面。"],
    [13, "这一期的来回切换看得很清楚。"], [14, "照着剪了上次去山里的片子。"], [15, "收藏起来周末再实践。"],
    [16, "以前老是忽略了风声和雨声。"], [17, "喜欢开头那组长镜头。"], [18, "刚好在学分镜。"],
    [19, "音乐慢慢淡出的地方感觉很舒服。"], [20, "跟着时间轴练了一遍。"], [21, "喜欢保留现场声音的处理。"],
  ]);
}

export function sampleSites() {
  return [
    digest("xiaohongshu", "用手机整理旅行片段", [
      [1, "求手机上导出字幕的方法。"], [2, "手机端怎么下载字幕？"], [3, "希望分享剪辑模板。"],
    ]),
    digest("douyin", "剪辑常用的三个技巧", [
      [1, "请问怎么调人声的音量？"], [2, "不用再讲模板了。"], [3, "导出字幕后时间轴怎么对齐？"],
    ]),
    samplePost(),
    digest("youtube", "A weekend travel edit", [
      [1, "How can I export subtitles as SRT?"], [2, "Please show the keyboard shortcuts."],
      [3, "No need for another color grading video."],
    ]),
  ];
}

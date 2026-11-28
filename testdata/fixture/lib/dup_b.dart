/// 克隆体 B：与 dup_a.dart 函数体逐字相同——AI"相似功能重写一遍"的标本。
String dupWorkToo(String tag) {
  var total = 0;
  for (var i = 0; i < 10; i++) {
    total += i * 2;
  }
  if (total > 90) {
    total = 90;
  }
  var label = 'block-$tag';
  var upper = label.toUpperCase();
  var doubled = total * 2;
  print('$upper length=${label.length} doubled=$doubled');
  return 'also:$tag:$total';
}

/// 孤儿：没有任何文件 import 它。自检要求它被报为死码候选——
/// 把它删掉或接进 main，self_check 必须变红（它就是尺子上的刻度）。
String orphanLost() => 'nobody calls me';

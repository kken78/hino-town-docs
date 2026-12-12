# 2人の読みが分かれた所を、画像で決める（3人めの読み。2026-12-13）

第1期の施策検証結果報告書を、2人（a・b）がページの画像から読んだ。分かれた所と、2人とも読めなかった所を、あなた（c）が画像で確認して決める。

- 分かれた所の一覧（欄の文）：/home/claude/seiri4/out/senryaku1/yomi/bun-chigai.tsv（doc、page、mae〔前の字〕、a〔a の字〕、b〔b の字〕、ato〔後ろの字〕。空白と「・」を除いて比べたもの。a か b が空なら、片方にだけ字がある）
- 2人の読み：/home/claude/seiri4/out/senryaku1/yomi/<a|b>/<doc>-p<page>.json（読んでよい。前後の文と欄を探すのに使う）
- 画像：/home/claude/seiri4/out/senryaku1/g/<doc>/p-<ページ>.jpg（170dpi）。もとの PDF は /mnt/user-data/uploads/hino-town-docs/sources_raw/<doc>.pdf。字が小さい所は、`pdftoppm -r 400 -f <p> -l <p> -x .. -y .. -W .. -H .. -png` などで、その部分だけ解像度を上げた画像を指定の /tmp に作って読む（もとが 200ppi の白黒の画像のページは、上げても字の形は増えないが、拡大して読む）。
- 値の欄で決める所（一覧の外）：
  - hyoka-h29-senryaku-kensho-3 p26 指標1の2行めの達成率（a「124.8%」、b「124.〓%」）
  - hyoka-r1-senryaku-kensho-2 p22 指標1「目標値（R2）」の達成率（69.8% か）、p31 指標1 H27 の実績（小学6年生 か）、p38 指標1 H30 の達成率（83.3% か）
  - hyoka-r1-senryaku-kensho p15 の指標2の基準値の欄
  - hyoka-r2-senryaku-kensho p36 指標2 の全部の値の桁の区切りの字（「,」か「.」か。値ごとに）
  - hyoka-r2-senryaku-kensho p70（施策3-15）のシートの検証結果の字と、同じ報告書の一覧表の 3-15 の R2 の行の検証結果の字（どのページかは a か b の読みで探す）
- 2人とも読めなかった欄（〓 のある所）：hyoka-r1-senryaku-kensho-2 p43 の④の欄、p4・p6・p21 の〓、hyoka-h29-senryaku-kensho-3 p21 の④の欄と p10 の②の末尾、hyoka-h29-senryaku-kensho-2 p11「長寿〓部」。
- 決まり：画像のとおり。読めた字だけを書く。推し量って埋めない。前後の文から字を補わない（文として自然かどうかで決めない）。読めないときは「yomenai」とし、何が妨げか（つぶれ、枠で切れ、縮小）を書く。原典の誤字に見える字も画像のとおり。
- 出力：/home/claude/seiri4/out/senryaku1/yomi/c/<あなたの番号>.tsv（タブ区切り。doc、page、basho〔一覧の行なら mae と ato、値なら欄の名前〕、a、b、kettei〔a／b／dochira-demo-nai／yomenai〕、ji〔画像で読んだ字〕、riyu）。指定された分を全部書く。途中で切り上げない。
- 作業用のプログラムと画像は指定された /tmp の下だけ。
- 終わったら、kettei ごとの数を報告する。

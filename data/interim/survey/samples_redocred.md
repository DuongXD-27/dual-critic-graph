# Re-DocRED: 10 bộ ba đúng + 10 lỗi sinh thử

Sinh tự động bằng `scripts/survey_rq0b.py` để xem tay (đề cương: 10+10 mẫu). Chưa phải benchmark.

## 10 bộ ba đúng (có câu bằng chứng)

- **Temagami** —located in the administrative territorial entity (P131)→ **Ontario**  
  > [Cassels Lake #0] Cassels Lake ( originally known as White Bear Lake ) is a lake located within the Municipality of Temagami , in the Nipissing District , Ontario , Canada .

- **Gaozu** —child (P40)→ **Li Shimin**  
  > [Li Jiancheng #0] Li Jiancheng (; 589 – July 2 , 626 , formally Crown Prince Yin ( , literally , " the hidden crown prince " ) , nickname Pishamen ( ; Sanskrit : Vaiśravaṇa ) , was the first crown prince of the Chinese dynasty Tang Dynasty .
  > [Li Jiancheng #1] He was the oldest son of the founding emperor Emperor Gaozu ( Li Yuan ) and the crown prince after the founding of the dynasty in 618 .
  > [Li Jiancheng #2] Li Jiancheng was murdered by his younger brother , Li Shimin , the Prince of Qin during Xuanwu Gate indident in 626 .

- **Sweeter** —country of origin (P495)→ **the United States**  
  > [Soldier (Gavin DeGraw song) #0] " Soldier " is a song by American recording artist Gavin DeGraw , taken from his fourth studio album , Sweeter .
  > [Soldier (Gavin DeGraw song) #2] It was released as the third and final single from the album in the United States , on September 24 , 2012 .

- **Southwest Ledge Light** —country (P17)→ **the United States**  
  > [New Haven Harbor #0] New Haven Harbor is an inlet on the north side of Long Island Sound in the state of Connecticut in the United States .
  > [New Haven Harbor #9] This lighthouse was replaced for navigation in 1877 by the offshore Southwest Ledge Light .

- **Summit County** —located in the administrative territorial entity (P131)→ **Colorado**  
  > [Heeney, Colorado #0] Heeney is a census - designated place in northern Summit County , Colorado , United States .

- **Here You Come Again** —has part (P527)→ **two doors down**  
  > [Two Doors Down #0] " Two Doors Down " was a song written and performed by Dolly Parton , which provided a 1978 U.S. country and pop hit for her .
  > [Two Doors Down #9] Parton also had the new version of " Two Doors Down " ( which omitted the first verse , and included an upbeat " sing - along " bridge ) replace the previous version on all subsequent pressings of Here You Come Again , making the earlier version something of a collectors ' item among Parton 's fans .
  > [Two Doors Down #3] It was included on Parton 's 1977 Here You Come Again album , but before Parton could release it as the album 's second single in March 1978 , singer Zella Lehr released a cover version that became a top ten U.S. country hit .

- **Pilot Sound** —located in the administrative territorial entity (P131)→ **Canada**  
  > [Cy Becker, Edmonton #0] Cy Becker is a neighbourhood in northeast Edmonton , Alberta , Canada and named after one of Alberta 's first bush pilots and finest wartime flying aces , Cy Becker staked his claim in history by making the first air mail delivery to remote northern communities .
  > [Cy Becker, Edmonton #1] Since then , in recognition of his contributions and those of many others , the City of Edmonton has identified an area in Edmonton 's northeast side as Pilot Sound .

- **Tuzantla** —country (P17)→ **Mexican**  
  > [Tuzantla #0] Tuzantla is a municipality in the eastern part of the Mexican state of Michoacán .

- **Glory and Gore** —publication date (P577)→ **11 March 2014**  
  > [Glory and Gore #0] " Glory and Gore " is a song by New Zealand singer Lorde from her debut studio album , Pure Heroine ( 2013 ) .
  > [Glory and Gore #1] The song was released on 11 March 2014 as the album 's fifth single by Lava Records and Republic Records .

- **Brewarrina Shire** —located in the administrative territorial entity (P131)→ **New South Wales**  
  > [Goodooga, New South Wales #1] It is near Brewarrina and Lightning Ridge , its closest neighbour .

## 10 lỗi sinh thử (đáp án theo cách sinh: REJECT)

- `wrong_direction` — gốc: Eighteenth Congress —country→ U.S.  
  sinh: **U.S.** —country (P17)→ **Eighteenth Congress**  
  > [Joshua Cushman #0] Joshua Cushman ( April 11 , 1761 – January 27 , 1834 ) was a U.S. Representative from Massachusetts and from Maine .
  > [Joshua Cushman #4] He served in the Massachusetts State Senate , and served as member of the Massachusetts House of Representatives .
  > [Joshua Cushman #5] Cushman was elected as Democratic - Republican from Massachusetts to the Sixteenth Congress ( March 4 , 1819 – March 3 , 1821 ) .
  > [Joshua Cushman #6] When the State of Maine was admitted into the Union , he was also elected as a Democratic - Republican member to the Seventeenth Congress , and reelected as an Adams - Clay Republican to the Eighteenth Congress ( March 4 , 1821 – March 3 , 1825 ) .

- `wrong_relation` — gốc: Duran Duran —has part→ Nick Rhodes  
  sinh: **Duran Duran** —chairperson (P488)→ **Nick Rhodes**  
  > [Arcadia (band) #0] Arcadia were a new wave British group formed in 1985 by Simon Le Bon , Nick Rhodes , and Roger Taylor of Duran Duran as a side project during a break in that band 's schedule .

- `wrong_relation` — gốc: Emily Maitlis —employer→ BBC  
  sinh: **Emily Maitlis** —educated at (P69)→ **BBC**  
  > [Newsnight #0] Newsnight is a weekday BBC Television current affairs programme which specialises in analysis and often robust cross - examination of senior politicians .
  > [Newsnight #1] The programme 's regular presenters are currently Kirsty Wark and Emily Maitlis .

- `wrong_relation` — gốc: California —country→ United States  
  sinh: **California** —territory claimed by (P1336)→ **United States**  
  > [Bear Valley Springs, California #0] Bear Valley Springs is a guarded - gate community in Kern County , California , United States .

- `wrong_entity` — gốc: Hispania —country→ Roman Empire  
  sinh: **Hispania** —country (P17)→ **Italy**  
  > [List of Spanish inventions and discoveries #2] While most of western and southern Europe suffered from the collapse of the Roman Empire , although declining , some regions of the former empire , Hispania ( the Iberian Peninsula ) , southern Italy , and the remainder of the Eastern Roman Empire or Byzantine Empire , did not to suffer from the full impact of the so - called Dark Ages when education collapsed with the collapse of the empire and most knowledge was lost .

- `wrong_entity` — gốc: George S. Patton Jr. —conflict→ World War II  
  sinh: **George S. Patton Jr.** —conflict (P607)→ **Tunisian Campaign**  
  > [Lloyd Fredendall #0] Lieutenant General Lloyd Ralston Fredendall ( December 28 , 1883 – October 4 , 1963 ) was a senior officer of the United States Army who fought during World War II .
  > [Lloyd Fredendall #3] After this setback , Fredendall was relieved of command of II Corps by General Dwight D. Eisenhower , the Supreme Allied Commander in North Africa , and replaced by Major General George S. Patton Jr. in March 1943 .

- `wrong_entity` — gốc: James Paul Maher —date of death→ July 31 , 1946  
  sinh: **James Paul Maher** —date of death (P570)→ **November 3 , 1865**  
  > [James P. Maher #0] James Paul Maher ( November 3 , 1865 – July 31 , 1946 ) was a U.S. Representative from New York .
  > [James P. Maher #11] Maher died in Keansburg on July 31 , 1946 .

- `not_stated_cooccur` — gốc: COMINCO —inception→ 2001  
  sinh: **COMINCO** —inception (P571)→ **2001**  
  > [Trail Smelter dispute #1] The smelter in Trail , British Columbia was historically operated by the Consolidated Mining and Smelting Company ( COMINCO ) until COMINCO merged with Teck in 2001 , and has processed lead and zinc since 1896 .

- `not_stated_cooccur` — gốc: Kunene River —located in the administrative territorial entity→ Angola  
  sinh: **Kunene River** —located in the administrative territorial entity (P131)→ **Angola**  
  > [Calueque #2] This dam is one of the last landmarks along the Kunene River , prior to the Kunene becoming a border feature between Angola and Namibia .

- `not_stated_cooccur` — gốc: CBBC —located in the administrative territorial entity→ UK  
  sinh: **CBBC** —located in the administrative territorial entity (P131)→ **UK**  
  > [CBBC #2] CBBC broadcasts from 7   am to 9   pm on the digital CBBC Channel , available on most UK digital platforms .

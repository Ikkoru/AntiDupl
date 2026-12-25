/*
* AntiDupl.NET Program (http://ermig1979.github.io/AntiDupl).
*
* Copyright (c) 2002-2018 Yermalayeu Ihar, 2013-2018 Borisov Dmitry.
*
* Permission is hereby granted, free of charge, to any person obtaining a copy 
* of this software and associated documentation files (the "Software"), to deal
* in the Software without restriction, including without limitation the rights
* to use, copy, modify, merge, publish, distribute, sublicense, and/or sell 
* copies of the Software, and to permit persons to whom the Software is 
* furnished to do so, subject to the following conditions:
*
* The above copyright notice and this permission notice shall be included in 
* all copies or substantial portions of the Software.
*
* THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR 
* IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, 
* FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE 
* AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER 
* LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
* OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
* SOFTWARE.
*/
using System;
using System.Collections.Generic;
using System.Text;

namespace AntiDupl.NET.WinForms
{
    static public class StringsDefaultRussian
    {
        static public void CopyTo(Strings s)
        {
            s.Name = "Russian";
            s.OriginalLanguageName = "Русский";
            
            s.OkButton_Text = "OK";
            s.CancelButton_Text = "Отмена";
            s.StopButton_Text = "Стоп";
            s.SetDefaultButton_Text = "По умолчанию";

            s.ErrorMessage_FileAlreadyExists = "Невозможно переименовать файл, так как файл с таким именем уже существует!";
            s.MainForm_SearchFoldersNotFound = "Эти папки из командной строки не существуют и не включены в поиск:\n{0}";
            s.MainForm_IgnoreFoldersNotFound = "Эти папки для исключения из командной строки не существуют и пропущены:\n{0}";
            s.ErrorMessage_SettingsFileUnreadable = "Не удалось прочитать файл настроек\n{0}\n\n{1}\n\nВместо него используются настройки по умолчанию; при закрытии программы они будут сохранены в этот файл. Копия нечитаемого файла сохранена как\n{2}";
            s.ErrorMessage_SettingsFileUnreadableNotCopied = "Не удалось прочитать файл настроек\n{0}\n\n{1}\n\nВместо него используются настройки по умолчанию; при закрытии программы они будут сохранены в этот файл. Скопировать файл не удалось: чтобы сохранить его, скопируйте его в другое место до закрытия программы.";

            s.WarningMessage_ChangeFileExtension = "Вы действительно хотите изменить расширение файла?";

            s.AboutProgramPanel_CopyrightLabel0_Text = "Copyright (c) 2002-2023 Ермолаев Игорь,";
            s.AboutProgramPanel_CopyrightLabel1_Text = "2013-2023 Борисов Дмитрий,";
            s.AboutProgramPanel_CopyrightLabel2_Text = "2023-2023 Edi61.";
            s.AboutProgramPanel_ComponentLabel_Text = "Компонент";
            s.AboutProgramPanel_VersionLabel_Text = "Версия";

            s.AboutProgramForm_Text = "О программе...";

            s.StartFinishForm_LoadImages_Text = "Загрузка файла картинок";
            s.StartFinishForm_LoadMistakes_Text = "Загрузка файла ошибок";
            s.StartFinishForm_LoadResults_Text = "Загрузка файла результатов";
            s.StartFinishForm_SaveImages_Text = "Сохранение файла картинок";
            s.StartFinishForm_SaveMistakes_Text = "Сохранение файла ошибок";
            s.StartFinishForm_SaveResults_Text = "Сохранение файла результатов";
            s.StartFinishForm_ClearTemporary_Text = "Удаление временных файлов";

            s.CoreOptionsForm_Text = "Опции";

            s.CoreOptionsForm_SearchTabPage_Text = "Поиск";
            s.CoreOptionsForm_SearchFileTypeGroupBox_Text = "Искать типы:";
            s.CoreOptionsForm_BmpCheckBox_Text = "BMP";
            s.CoreOptionsForm_GifCheckBox_Text = "GIF";
            s.CoreOptionsForm_JpegCheckBox_Text = "JPEG";
            s.CoreOptionsForm_PngCheckBox_Text = "PNG";
            s.CoreOptionsForm_TiffCheckBox_Text = "TIFF";
            s.CoreOptionsForm_EmfCheckBox_Text = "EMF";
            s.CoreOptionsForm_WmfCheckBox_Text = "WMF";
            s.CoreOptionsForm_ExifCheckBox_Text = "EXIF";
            s.CoreOptionsForm_IconCheckBox_Text = "ICON";
            s.CoreOptionsForm_Jp2CheckBox_Text = "JP2";
            s.CoreOptionsForm_PsdCheckBox_Text = "PSD";
            s.CoreOptionsForm_DdsCheckBox_Text = "DDS";
            s.CoreOptionsForm_TgaCheckBox_Text = "TGA";
            s.CoreOptionsForm_WebpCheckBox_Text = "WEBP";
            s.CoreOptionsForm_HeifCheckBox_Text = "HEIF";
            s.CoreOptionsForm_AvifCheckBox_Text = "AVIF";
            s.CoreOptionsForm_JxlCheckBox_Text = "JXL";
            s.CoreOptionsForm_SearchSystemCheckBox_Text = "Искать системные каталоги/файлы";
            s.CoreOptionsForm_SearchHiddenCheckBox_Text = "Искать скрытые каталоги/файлы";

            s.CoreOptionsForm_CompareTabPage_Text = "Сравнение";
            s.CoreOptionsForm_CheckOnEqualityCheckBox_Text = "Искать дублирующие картинки";
            s.CoreOptionsForm_TransformedImageCheckBox_Text = "Искать повернутые и зеркальные дубликаты";
            s.CoreOptionsForm_ShiftedImageCheckBox_Text = "Искать дубликаты со сдвигом изображения";
            s.CoreOptionsForm_SizeControlCheckBox_Text = "Учитывать размер картинок";
            s.CoreOptionsForm_TypeControlCheckBox_Text = "Учитывать тип картинок";
            s.CoreOptionsForm_RatioControlCheckBox_Text = "Учитывать соотношение ширины/высоты картинок";
            s.CoreOptionsForm_AlgorithmComparingLabeledComboBox_Text = "Алгоритм сравнения изображений";
            s.CoreOptionsForm_AlgorithmComparingLabeledComboBox_SquaredSum = "Среднеквадратичная разность";
            s.CoreOptionsForm_AlgorithmComparingLabeledComboBox_LocalColor = "Локальная разность цвета";
            s.CoreOptionsForm_AlgorithmComparingLabeledComboBox_Butteraugli = "Перцептивная (Butteraugli)";
            s.CoreOptionsForm_AlgorithmComparingLabeledComboBox_ButteraugliAligned = "Перцептивная с выравниванием (обрезка, сдвиг)";
            s.CoreOptionsForm_ThresholdDifferenceLabeledComboBox_Text = "Пороговая разность";
            s.CoreOptionsForm_ThresholdHintLabel_Text = "{0:0.##}: только копии; {1:0.##}: и варианты";
            s.CoreOptionsForm_ButteraugliSizeLabeledComboBox_Text = "Размер для сравнения Butteraugli (длинная сторона)";
            s.CoreOptionsForm_ButteraugliExplainedCheckBox_Text = "Butteraugli: пары выше порога оценивать повторно без учёта масштабирования, резкости и сдвига цвета";
            s.CoreOptionsForm_ButteraugliPeakCheckBox_Text = "Butteraugli: отмечать пары, у которых отличие сосредоточено в одном месте (!)";
            s.CoreOptionsForm_TileMarksCheckBox_Text = "Отмечать пары, файлы которых совпадают местами, но не везде (# =)";
            s.CoreOptionsForm_TilePairsCheckBox_Text = "Показывать такие пары и выше порога (больше вариантов)";
            s.CoreOptionsForm_AlignedPairsCheckBox_Text = "Поиск с выравниванием: показывать совпадающие при наложении пары и выше порога (~, больше вариантов)";
            s.CoreOptionsForm_MinimalImageSizeLabeledIntegerEdit_Text = "Минимальная ширина/высота картинок";
            s.CoreOptionsForm_MaximalImageSizeLabeledIntegerEdit_Text = "Максимальная ширина/высота картинок";
            s.CoreOptionsForm_CompareInsideOneSearchPathCheckBox_Text = "Сравнивать картинки из одного пути поиска друг с другом";
            s.CoreOptionsForm_RememberThresholdsCheckBox_Text = "Запоминать порог каждого алгоритма";
            s.CoreOptionsForm_SkipHardlinksCheckBox_Text = "Не сравнивать жесткие ссылки на один файл";
            s.CoreOptionsForm_CompareInsideOneFolderCheckBox_Text = "Сравнивать картинки внутри одного каталога";

            s.CoreOptionsForm_DefectTabPage_Text = "Дефекты";
            s.CoreOptionsForm_CheckOnDefectCheckBox_Text = "Проверять на дефекты";
            s.CoreOptionsForm_CheckOnBlockinessCheckBox_Text = "Проверять на блочность";
            s.CoreOptionsForm_BlockinessThresholdLabeledComboBox_Text = "Порог блочности";
            s.CoreOptionsForm_CheckOnBlockinessOnlyNotJpegCheckBox_Text = "Проверять на блочность только для не Jpeg";
            s.CoreOptionsForm_CheckOnBlurringCheckBox_Text = "Проверять на размытость";
            s.CoreOptionsForm_BlurringThresholdLabeledComboBox_Text = "Порог размытости";
            s.CoreOptionsForm_ReadJpegHistoryCheckBox_Text = "Находить пересохранения JPEG и WebP (LL: без потерь)";

            s.CoreOptionsForm_AdvancedTabPage_Text = "Дополнительные";
            s.CoreOptionsForm_DeleteToRecycleBinCheckBox_Text = "Удалять в корзину";
            s.CoreOptionsForm_MistakeDataBaseCheckBox_Text = "Запоминать ложные срабатывания";
            s.CoreOptionsForm_RatioResolutionLabeledComboBox_Text = "Точность соотношения ширины/высоты картинок";
            s.CoreOptionsForm_CompareThreadCountLabeledComboBox_Text = "Количество потоков сравнения";
            s.CoreOptionsForm_CompareThreadCountLabeledComboBox_Description_0 = "Авто";
            s.CoreOptionsForm_CollectThreadCountLabeledComboBox_Text = "Количество потоков загрузки";
            s.CoreOptionsForm_CollectThreadCountLabeledComboBox_Description_0 = "Авто";
            s.CoreOptionsForm_ReducedImageSizeLabeledComboBox_Text = "Отнормированный размер картинок (среднеквадратичная, SSIM)";
            s.CoreOptionsForm_UndoQueueSizeLabeledIntegerEdit_Text = "Размер очереди отмены";
            s.CoreOptionsForm_ResultCountMaxLabeledIntegerEdit_Text = "Максимальное количество результатов";
            s.CoreOptionsForm_IgnoreFrameWidthLabeledComboBox_Text = "Ширина игнорируемой рамки картинки";
            s.CoreOptionsForm_TransparentAsShownCheckBox_Text = "Улучшенное сравнение прозрачных картинок";
            s.CoreOptionsForm_IgnoreTransparentCheckBox_Text = "Игнорировать прозрачные области в обеих картинках";
            s.CoreOptionsForm_AlignedLevelLabeledComboBox_Text = "Мин. находимая обрезка (поиск с выравниванием)";
            s.CoreOptionsForm_AlignedLevelLabeledComboBox_Auto = "Авто: ограничено памятью и временем";
            s.CoreOptionsForm_AlignedLevelLabeledComboBox_Level1 = "1/50 картинки, 0,7 ГБ / 10\u202F000 файлов";
            s.CoreOptionsForm_AlignedLevelLabeledComboBox_Level2 = "1/70 картинки, 1,4 ГБ / 10\u202F000 файлов";
            s.CoreOptionsForm_AlignedLevelLabeledComboBox_Level3 = "1/90 картинки, 2,8 ГБ / 10\u202F000 файлов";
            s.CoreOptionsForm_AlignedLevelLabeledComboBox_Level4 = "1/100 картинки, 4,4 ГБ / 10\u202F000 файлов";
            s.CoreOptionsForm_AlignedTimeLimitLabeledIntegerEdit_Text = "Лимит времени наложения картинок, мин (0 = нет)";
            s.CoreOptionsForm_UseLibJpegTurboCheckBox_Text = "Использовать libjpeg-turbo";
            s.CoreOptionsForm_ButteraugliCacheSizeLabeledIntegerEdit_Text = "Предел ОЗУ для изображений Butteraugli, МБ (0: нет)";
            s.CoreOptionsForm_ButteraugliCachePercentLabeledIntegerEdit_Text = "Предел ОЗУ для изображений Butteraugli, % свободной";

            s.CoreOptionsForm_HighlightTabPage_Text = "Подсветка";
            s.CoreOptionsForm_HighlightDifferenceCheckBox_Text = "Подсветка различий";
            s.CoreOptionsForm_DifrentValue_Text = "Величина различия";
            s.CoreOptionsForm_NotHighlightIfFragmentsMoreThemCheckBox_Text = "Не подсвечивать различия, если фрагментов больше чем:";
            s.CoreOptionsForm_MaxFragmentsForDisableHighlightLabeledIntegerEdit_Text = "Максимально количество фрагментов для отключения подсветки";
            s.CoreOptionsForm_HighlightAllDifferencesCheckBox_Text = "Подсвечивать все различия";
            s.CoreOptionsForm_MaxFragmentsForHighlightLabeledIntegerEdit_Text = "Максимально количество фрагментов для подсветки";
            s.CoreOptionsForm_AmountOfFragmentsOnXLabeledIntegerEdit_Text = "Количество фрагментов по X";
            s.CoreOptionsForm_AmountOfFragmentsOnYLabeledIntegerEdit_Text = "Количество фрагментов по Y";
            s.CoreOptionsForm_NormalizedSizeOfImageLabeledIntegerEdit_Text = "Нормированный размер изображения";
            s.CoreOptionsForm_PenThicknessLabeledIntegerEdit_Text = "Толшина рамки выделения";
            s.CoreOptionsForm_IgnoreCompressionNoiseCheckBox_Text = "Не учитывать шум сжатия (медленнее), от";
            s.CoreOptionsForm_PerceptualThresholdValue_Text = "";

            s.CoreOptionsForm_ImageDiffTabPage_Text = "Разница изображений инструмент";
            s.CoreOptionsForm_ImageDiffExecutablePathLabeledStringEdit_Text = "Исполняемый путь:";
            s.CoreOptionsForm_ImageDiffExecutableArgumentsLabeledStringEdit_Text = "Исполняемые аргументы (данные \"%1\" \"%2\"):";
            s.CoreOptionsForm_ImageDiff2ExecutablePathLabeledStringEdit_Text = "Второй инструмент, исполняемый путь:";
            s.CoreOptionsForm_ImageDiff2ExecutableArgumentsLabeledStringEdit_Text = "Второй инструмент, исполняемые аргументы (данные \"%1\" \"%2\"):";

            s.CorePathsForm_Text = "Пути";
            s.CorePathsForm_SearchTabPage_Text = "Искать";
            s.CorePathsForm_IgnoreTabPage_Text = "Пропускать";
            s.CorePathsForm_ValidTabPage_Text = "Проверено";
            s.CorePathsForm_DeleteTabPage_Text = "Удалять";
            s.CorePathsForm_AddFolderButton_Text = "Добавить каталог";
            s.CorePathsForm_AddFilesButton_Text = "Добавить файлы";
            s.CorePathsForm_ChangeButton_Text = "Изменить";
            s.CorePathsForm_RemoveButton_Text = "Убрать";
            s.CorePathsForm_IgnoreFilenameFilter_Text = "Фильтр имен файлов (Regex):";
            s.CorePathsForm_SearchCheckedListBox_ToolTip_Text = "Установленный флажок означает поиск внутри поддиректорий указанной директории.";

            s.ProgressUtils_Completed = "завершено {0}%";
            s.ProgressUtils_5HoursRemaining = "осталось {0} часов";
            s.ProgressUtils_2HoursRemaining = "осталось {0} часа";
            s.ProgressUtils_5MinutesRemaining = "осталось {0} минут";
            s.ProgressUtils_2MinutesRemaining = "осталось {0} минуты";
            s.ProgressUtils_5SecondsRemaining = "осталось {0} секунд";

            s.ProgressForm_DeleteDefect = "Удаление испорченных картинок в выделенных результатах";
            s.ProgressForm_DeleteFirst = "Удаление первых картинок в выделенных результатах";
            s.ProgressForm_DeleteSecond = "Удаление вторых картинок в выделенных результатах";
            s.ProgressForm_DeleteBoth = "Удаление всех парных картинок в выделенных результатах";
            s.ProgressForm_PerformHint = "Автоматическая обработка выделенных результатов";
            s.ProgressForm_Mistake = "Пометка выделенных результатов как ошибочных";
            s.ProgressForm_RenameCurrent = "Переименование/перемещение изображений";
            s.ProgressForm_RefreshResults = "Обновление результатов";
            s.ProgressForm_Undo = "Отмена действия";
            s.ProgressForm_Redo = "Повторение действия";

            s.SearchExecuterForm_Result = "Обработка результатов";
            s.SearchExecuterForm_Search = "Поиск";
            s.SearchExecuterForm_AlignedPlan = "фрагменты от ~{0}, всего ~{1}";
            s.SearchExecuterForm_Aligning = "Поиск фрагментов от ~{0}: осталось ~{1}";
            s.SearchExecuterForm_Stopped = "Остановка поиска";
            s.SearchExecuterForm_ResultLimitMessage = "Поиск остановился на {0} результатах из-за настройки {1} > {2} > {3}.\nУвеличьте предел и повторите поиск на случай, если другие дубликаты были пропущены.";
            s.SearchExecuterForm_MinimizeToTaskbarButton_Text = "Свернуть";
            s.AlignedMemoryForm_Text = "Недостаточно памяти для самых малых фрагментов";
            s.AlignedMemoryForm_Size = "Размер поиска: {0:N0} файлов.";
            s.AlignedMemoryForm_Needed = "Нужно ОЗУ: ~{0} (для наименьшего фрагмента ~{1}).";
            s.AlignedMemoryForm_NeededLowest = "Нужно ОЗУ: ~{0} (для самой лёгкой настройки: наименьший фрагмент ~{1}).";
            s.AlignedMemoryForm_Free = "Свободно ОЗУ для этого поиска: {0} (за вычетом запаса для Windows и других программ).";
            s.AlignedMemoryForm_Instead = "Вместо этого ищутся фрагменты от ~{0} (нужно ~{1}).";
            s.AlignedMemoryForm_ContinuesForced = "Поиск продолжится с вашей настройкой, но Windows может переносить память на диск.\nЭто может замедлить поиск и другие программы, а некоторые программы, включая эту, могут дать сбой.";
            s.AlignedMemoryForm_ContinuesLowest = "Поиск продолжится, но Windows может переносить память на диск.\nЭто может замедлить поиск и другие программы, а некоторые программы, включая эту, могут дать сбой.";
            s.AlignedMemoryForm_Choices = "Чтобы найти фрагменты меньше, можно:\n\u2022 дождаться конца поиска, просмотреть результаты, удалить или переместить файлы и повторить поиск с меньшим числом картинок;\n\u2022 остановить поиск и искать в меньшем числе папок за раз;\n\u2022 остановить поиск, закрыть другие программы, чтобы освободить память, и начать поиск заново.";
            s.AlignedMemoryForm_ChoicesForced = "Можно:\n\u2022 дождаться медленного окончания поиска;\n\u2022 остановить поиск и искать в меньшем числе папок за раз;\n\u2022 остановить поиск, закрыть другие программы, чтобы освободить память, и начать поиск заново;\n\u2022 остановить поиск, выбрать «Авто» в Опции > Дополнительные > Мин. находимая обрезка и начать поиск заново.";
            s.AlignedMemoryForm_ChoicesLowest = "Можно:\n\u2022 дождаться медленного окончания поиска;\n\u2022 остановить поиск и искать в меньшем числе папок за раз;\n\u2022 остановить поиск, закрыть другие программы, чтобы освободить память, и начать поиск заново.";
            s.AlignedMemoryForm_TimeText = "Недостаточно времени для самых малых фрагментов";
            s.AlignedMemoryForm_TimeNeeded = "Нужно времени на наложение: ~{0} (для наименьшего фрагмента ~{1}).";
            s.AlignedMemoryForm_TimeNeededLowest = "Нужно времени на наложение: ~{0} (для самой лёгкой настройки: наименьший фрагмент ~{1}).";
            s.AlignedMemoryForm_TimeLimit = "Лимит времени: {0} (Опции > Дополнительные > Лимит времени наложения картинок).";
            s.AlignedMemoryForm_TimeInstead = "Вместо этого ищутся фрагменты от ~{0} (нужно ~{1}).";
            s.AlignedMemoryForm_TimeContinuesForced = "Поиск продолжится с вашей настройкой.";
            s.AlignedMemoryForm_TimeContinuesLowest = "Поиск продолжится с самой лёгкой настройкой.";
            s.AlignedMemoryForm_TimeChoices = "Чтобы найти фрагменты меньше, можно:\n\u2022 дождаться конца поиска, просмотреть результаты, удалить или переместить файлы и повторить поиск с меньшим числом картинок;\n\u2022 остановить поиск и искать в меньшем числе папок за раз;\n\u2022 остановить поиск, увеличить лимит времени и начать поиск заново.";
            s.AlignedMemoryForm_TimeChoicesForced = "Можно:\n\u2022 дождаться окончания поиска;\n\u2022 остановить поиск и искать в меньшем числе папок за раз;\n\u2022 остановить поиск, выбрать «Авто» в Опции > Дополнительные > Мин. находимая обрезка и начать поиск заново.";
            s.AlignedMemoryForm_TimeChoicesLowest = "Можно:\n\u2022 дождаться окончания поиска;\n\u2022 остановить поиск и искать в меньшем числе папок за раз.";
            s.AlignedMemoryForm_Gigabytes = "{0:0.0} ГБ";
            s.AlignedMemoryForm_StopButton_Text = "Остановить поиск";
            s.AlignedMemoryForm_CloseButton_Text = "Закрыть";
            s.AlignedMemoryForm_Level1 = "1/50";
            s.AlignedMemoryForm_Level2 = "1/70";
            s.AlignedMemoryForm_Level3 = "1/90";
            s.AlignedMemoryForm_Level4 = "1/100";
            s.AlignedSearch_Minutes = "{0} мин";
            s.AlignedSearch_Hours = "{0} ч {1} мин";
            s.AlignedSearch_Days = "{0} дн. {1} ч";

            s.SearchExecuterForm_MinimizeToSystrayButton_Text = "Фоновый режим";

            s.ResultsPreviewBase_NextButton_ToolTip_Text = "Перейти к следующему результату";
            s.ResultsPreviewBase_PreviousButton_ToolTip_Text = "Перейти к предыдущему результату";

            s.ResultsPreviewDuplPair_DeleteFirstButton_ToolTip_Text = "Удалить первую картинку";
            s.ResultsPreviewDuplPair_DeleteSecondButton_ToolTip_Text = "Удалить вторую картинку";
            s.ResultsPreviewDuplPair_DeleteBothButton_ToolTip_Text = "Удалить обе картинки";
            s.ResultsPreviewDuplPair_RenameFirstToSecondButton_ToolTip_Text = "Заместить вторую картинку первой";
            s.ResultsPreviewDuplPair_RenameSecondToFirstButton_ToolTip_Text = "Заместить первую картинку второй";
            s.ResultsPreviewDuplPair_MistakeButton_ToolTip_Text = "Пометить текущий результат как ошибочный";
            s.ResultsPreviewDuplPair_OpenBothFoldersButton_ToolTip_Text = "Откройте обе содержащие папки";
            s.ResultsPreviewDuplPair_OpenBothImagesButton_ToolTip_Text = "Откройте оба изображения";
            s.ResultsPreviewDuplPair_ExternDiffImagesButton_ToolTip_Text = "Открыть разницу изображений с помощью внешнего инструмента";
            s.ResultsPreviewDuplPair_ExternDiffImages2Button_ToolTip_Text = "Открыть разницу изображений с помощью второго внешнего инструмента";

            s.ResultsPreviewDefect_DeleteButton_ToolTip_Text = "Удалить картинку";
            s.ResultsPreviewDefect_MistakeButton_ToolTip_Text = "Пометить текущий результат как ошибочный";

            s.ResultRowSetter_DefectIcon_ToolTip_Text = "Дефектная картинка";
            s.ResultRowSetter_DuplPairIcon_ToolTip_Text = "Дублирующая пара картинок";

            s.ResultRowSetter_UnknownDefectIcon_ToolTip_Text = "Неизвестный дефект";
            s.ResultRowSetter_JpegEndMarkerIsAbsentIcon_ToolTip_Text = "Отсутствует маркер конца JPEG файла";
            s.ResultRowSetter_blockinessIcon_ToolTip_Text = "Блочное изображение";
            s.ResultRowSetter_blurringIcon_ToolTip_Text = "Размытое изображение";

            s.ResultRowSetter_DeleteDefectIcon_ToolTip_Text = "Удалить картинку";
            s.ResultRowSetter_DeleteFirstIcon_ToolTip_Text = "Удалить первую картинку";
            s.ResultRowSetter_DeleteSecondIcon_ToolTip_Text = "Удалить вторую картинку";
            s.ResultRowSetter_RenameFirstToSecondIcon_ToolTip_Text = "Заместить вторую картинку первой";
            s.ResultRowSetter_RenameSecondToFirstIcon_ToolTip_Text = "Заместить первую картинку второй";

            s.ResultRowSetter_Turn_0_Icon_ToolTip_Text = "Оригинал";
            s.ResultRowSetter_Turn_90_Icon_ToolTip_Text = "Повернутый на 90°";
            s.ResultRowSetter_Turn_180_Icon_ToolTip_Text = "Повернутый на 180°";
            s.ResultRowSetter_Turn_270_Icon_ToolTip_Text = "Повернутый на 270°";
            s.ResultRowSetter_MirrorTurn_0_Icon_ToolTip_Text = "Горизонтально отраженный";
            s.ResultRowSetter_MirrorTurn_90_Icon_ToolTip_Text = "Горизонтально отраженный и повернутый на 90°";
            s.ResultRowSetter_MirrorTurn_180_Icon_ToolTip_Text = "Горизонтально отраженный и повернутый на 180°";
            s.ResultRowSetter_MirrorTurn_270_Icon_ToolTip_Text = "Горизонтально отраженный и повернутый на 270°";

            s.ResultRowSetter_Difference_HardLink_ToolTip_Text = "Жесткие ссылки: оба имени - один файл";
            s.ResultRowSetter_Difference_ByteIdentical_ToolTip_Text = "Одинаковые файлы";
            s.SelectableLabel_Copy_Text = "Копировать";
            s.ResultCountsPanel_CurrentShort_Text = "Текущ.";
            s.ResultCountsPanel_SelectedShort_Text = "Выдел.";
            s.ResultRowSetter_Difference_PixelIdentical_ToolTip_Text = "Одинаковые изображения, файлы различаются";
            s.ResultRowSetter_Difference_Explained_ToolTip_Format = "{0} без учёта масштабирования, резкости и сдвига цвета; {1} как есть";
            s.ResultRowSetter_Difference_Peak_ToolTip_Format = "{0}\n! Отличие сосредоточено в одном месте (на {1} выше остальных отличий изображения): возможна небольшая правка";
            s.ResultRowSetter_Difference_Part_ToolTip_Format = "{0}\n# {1} % изображения совпадает в обоих файлах, а остальное нет: изменена часть";
            s.ResultRowSetter_Difference_Shared_ToolTip_Format = "{0}\n= {1} % изображения совпадает в обоих файлах: остальное изменено или файл пересохранён с теми же настройками";
            s.ResultRowSetter_Difference_Laid_ToolTip_Format = "{0}\nИзмерено по общей части наложенных картинок: одна обрезана или сдвинута";
            s.ResultRowSetter_Difference_Over_ToolTip_Format = "{0}\n~ Выше порога, но при наложении картинки совпадают: одна перекрашена, помечена или изменена, либо это её обрезка";

            s.ResultsFilter_Title_Text = "Показывать пары";
            s.ResultsFilter_ToolTip_Text = "Показывать пары: все, без отметки варианта (! # = ~) или с ней";
            s.ResultsFilter_All_Text = "Все";
            s.ResultsFilter_Unmarked_Text = "Без отметки";
            s.ResultsFilter_Marked_Text = "С отметкой";
            s.ResultsFilter_Count_Format = "{0}: {1} из {2}";

            s.ResultsListView_Type_Column_Text = "Тип";
            s.ResultsListView_Group_Column_Text = "Группа";
            s.ResultsListView_GroupSize_Column_Text = "Размер группы";
            s.ResultsListView_Difference_Column_Text = "Различие";
            s.ResultsListView_Defect_Column_Text = "Тип дефекта";
            s.ResultsListView_Transform_Column_Text = "Трансформация";
            s.ResultsListView_Hint_Column_Text = "Рекомендация";
            s.ResultsListView_ColumnWidth_Text = "Ширина, пикс.";
            
            s.ResultsListView_FileName_Column_Text = "Имя";
            s.ResultsListView_FileDirectory_Column_Text = "В каталоге";
            s.ResultsListView_ImageSize_Column_Text = "Размеры";
            s.ResultsListView_ImageType_Column_Text = "Тип картинки";
            s.ResultsListView_Blockiness_Column_Text = "Блочность";
            s.ResultsListView_Blurring_Column_Text = "Размытие";
            s.ResultsListView_FileSize_Column_Text = "Размер";
            s.ResultsListView_FileTime_Column_Text = "Дата изменения";

            s.ResultsListView_FirstFileName_Column_Text = "1: Имя";
            s.ResultsListView_FirstFileDirectory_Column_Text = "1: В каталоге";
            s.ResultsListView_FirstImageSize_Column_Text = "1: Размеры";
            s.ResultsListView_FirstImageType_Column_Text = "1: Тип картинки";
            s.ResultsListView_FirstBlockiness_Column_Text = "1: Блочность";
            s.ResultsListView_FirstBlurring_Column_Text = "1: Размытие";
            s.ResultsListView_FirstFileSize_Column_Text = "1: Размер";
            s.ResultsListView_FirstFileTime_Column_Text = "1: Дата изменения";
            s.ResultsListView_SecondFileName_Column_Text = "2: Имя";
            s.ResultsListView_SecondFileDirectory_Column_Text = "2: В каталоге";
            s.ResultsListView_SecondImageSize_Column_Text = "2: Размеры";
            s.ResultsListView_SecondImageType_Column_Text = "2: Тип картинки";
            s.ResultsListView_SecondBlockiness_Column_Text = "2: Блочность";
            s.ResultsListView_SecondBlurring_Column_Text = "2: Размытие";
            s.ResultsListView_SecondFileSize_Column_Text = "2: Размер";
            s.ResultsListView_SecondFileTime_Column_Text = "2: Дата изменения";
            s.ResultsListView_Quality_Column_Text = "Качество";
            s.ResultsListView_FirstQuality_Column_Text = "1: Качество";
            s.ResultsListView_SecondQuality_Column_Text = "2: Качество";
            s.ResultsListView_Restore_Column_Text = "Восст.";
            s.ResultsListView_FirstRestore_Column_Text = "1: Восст.";
            s.ResultsListView_SecondRestore_Column_Text = "2: Восст.";
            s.ResultsListView_Restore_Column_ToolTip_Text = "Чего стоит JPEG после восстановления: качество обычного JPEG 4:4:4,\nстоль же близкого к оригиналу; оценка по самому файлу.\nВосстановители, от лучшего:\nSwinIR (самый медленный) \u2248 FBCNN \u22D9 jpegQS \u2265 прочие методы без нейросетей.\nЧисло дано для лучшего из SwinIR и FBCNN на этом файле, оба в пределах\nтого, что хранит файл: SwinIR впереди только ниже качества около 60.\nПрограмма показывает картинку FBCNN (Вид, Показывать JPEG восстановленными).\nОценка: для половины файлов в пределах 2,5 пункта, для одного из десяти\nошибка 12 и больше; хуже всего на низких качествах.\nq83?: для этого файла оценка менее надёжна. Примерно у одного такого\nчисла из пяти ошибка 15 и больше, у остальных — у одного из семидесяти.\nМожет быть ниже собственного числа файла: файл 4:2:0 с пострадавшими\nцветными краями стоит меньше своего числа, восстановлен он или нет.\n~q63: файл с потерями, который ничто не восстанавливает, как качество JPEG,\nкоторому он равен; показывается рядом с файлом, у которого число есть.\nПусто: не JPEG; JPEG, пересохранённый из более сильного, чьи прежние\nповреждения остаются; или оценки нет (поиск пересохранений JPEG и WebP выключен).\nКрасным: худший из пары после восстановления, если числа отстоят дальше,\nчем оба могут ошибаться: больше для q83?, 10 для ~q63.\nВосстановленный JPEG остаётся ниже файла без потерь.";
            s.ImagePreviewPanel_Upscaled_ToolTip_Text = "Скорее всего, увеличено из картинки размером с другую или чуть больше:\nпри уменьшении до её размера его самые чёткие линии мягче, чем у другой.\nЗначит, деталей в нём примерно как в другой; сжатие может быть и лучше.\nЧёткость линий {0:F2} (считается меньше 0,865)";
            s.ImagePreviewPanel_Reduced_ToolTip_Text = "Самые чёткие линии другой, большей картинки, уменьшенной до этого размера,\nне мягче, чем у этой: настоящая большая копия или увеличенная\nс последующей резкостью или нейросетью.\nЧёткость линий {0:F2} (считается от 0,865)";
            s.ImagePreviewPanel_UpscaledResdet_ToolTip_Text = "Она также показывает увеличение из размера другой, по ширине и по высоте:";
            s.ImagePreviewPanel_UpscaledResdetOnly_ToolTip_Text = "Скорее всего, увеличено из размера другой.\nОна показывает увеличение из него по ширине и по высоте:";
            s.ImagePreviewPanel_Source_ToolTip_Text = "Другую, большую картинку, скорее всего, увеличили из размера этой.\nОна показывает увеличение из него по ширине и по высоте:";
            s.ImagePreviewPanel_SourceCopies_ToolTip_Text = "Большие копии, вероятно, увеличены из размера этой:\n{0} из них показывают увеличение из него по ширине или по высоте.\nВ другой:";
            s.ImagePreviewPanel_LikelySource_ToolTip_Text = "Другую, большую картинку, возможно, увеличили из размера этой.\nОна показывает увеличение из него только с одной стороны:";
            s.ImagePreviewPanel_ScaleSize_ToolTip_Text = "искомый размер: {0:F0} × {1:F0}\n(вся большая картинка в масштабе меньшей)";
            s.ImagePreviewPanel_ScaleResdet_ToolTip_Text = "спектр большей: уверенность resdet {0:F2} по ширине, {1:F2} по высоте\n(считается от 0,60)";
            s.ImagePreviewPanel_ScaleEcho_ToolTip_Text = "размер, найденный resdet, совпадает со следами собственных блоков 8×8\nбольшего JPEG, поэтому там он считается только от 0,75";
            s.ImagePreviewPanel_ScaleGrid_ToolTip_Text = "в большей видны блоки 8×8 JPEG размером с меньшую:\nсила {0:F1} по ширине, {1:F1} по высоте (считается от 5,0)";
            s.ImagePreviewPanel_ScalePending_ToolTip_Text = "Измеряется: метка может появиться через мгновение";
            s.ImagePreviewPanel_Original_ToolTip_Text = "Скорее всего, не увеличено: мелкие детали такие, как у картинки,\nсохранённой в своём размере. В проверках эту метку получила 1 из 100\nувеличенных и лишь около половины настоящих, поэтому\nеё отсутствие ни о чём не говорит.\nОценка {0:F2} (считается от -1,83 и ниже)";
            s.ImagePreviewPanel_AiUpscaled_ToolTip_Text = "Увеличено нейросетью: линии нарисованы заново, чистые там,\nгде у картинки такого размера был бы шум или следы сжатия.\nВ проверках её получила и 1 из 1000 неувеличенных картинок.\nОценка {0:F1} (считается выше 12,2)";
            s.ImagePreviewPanel_AiUpscaledLikely_ToolTip_Text = "Возможно, увеличено нейросетью: линии будто нарисованы заново.\nВ проверках её получила и 1 из 100 неувеличенных картинок.\nОценка {0:F1} (считается выше 5,5, наверняка — выше 12,2)";
            s.ResultsPreviewDuplPair_RestoreJpegsButton_ToolTip_Text = "Показывать JPEG восстановленными: без повреждений от сжатия, файлы не меняются";
            s.MainMenu_View_RestoreJpegsMenuItem_Text = "Показывать JPEG восстановленными";
            s.MainMenu_View_RestoreJpegsMenuItem_Missing_Text = "Нет файлов нейросетей: fbcnn_color.onnx и fbcnn_gray_double.onnx в папке {0}";
            s.ImagePreviewPanel_Restoring_Text = "восстановление {0} %";
            s.ImagePreviewPanel_Restoring_ToolTip_Text = "Пока восстановленное изображение не готово, файл показан как есть";
            s.ImagePreviewPanel_Restored_Text = "восстановлено";
            s.ImagePreviewPanel_Restored_ToolTip_Text = "Показано без повреждений JPEG, по оценке нейросети: слабые детали могут быть неверны.\nИзображение выглядит как качество {0}; файл сохранён примерно с {1}.";
            s.ImagePreviewPanel_RestoredHeld_ToolTip_Text = "В пределах того, что хранит файл.";
            s.ImagePreviewPanel_RestoredNotHeld_ToolTip_Text = "Вероятно, раньше сохранялось с более низким качеством. Файл хранит те повреждения как часть изображения, поэтому восстановленное изображение к нему не привязано.";
            s.ImagePreviewPanel_RestoredOnProcessor_ToolTip_Text = "Выполнено процессором: видеокарту использовать не удалось.";
            s.ImagePreviewPanel_NotRestored_Text = "как есть";
            s.ImagePreviewPanel_NotRestored_ToolTip_Text = "Восстанавливаются только файлы JPEG, серые или обычные цветные, до {0} мегапикселей";
            s.ImagePreviewPanel_Quality_ToolTip_Text ="Как файл хранит изображение:\nlossless — без потерь;\npalette — без потерь, не больше 256 цветов\n(как нарисовано или с урезанными цветами);\nq85 — качество JPEG по таблице квантования\n(~q85, если таблица своя у программы);\nWebP q75, AVIF q60, HEIC q70 — качество по шкале самого формата,\nа не JPEG (WebP q75 — примерно как JPEG q60,\nAVIF q60 и HEIC q50 — примерно как q75).\nЧисло AVIF значит одно и то же только у файлов, чьи кодировщики\nзадают шаги одинаково; прочие AVIF сравниваются как два формата;\nJXL q90 — качество JPEG XL с потерями по шкале cjxl, по дистанции\nиз заголовков (JXL ~q90, если уверенности меньше);\nq85 in JXL — JPEG, сохранённый в файле JPEG XL без новых потерь\n(~q85 in JXL, если читаются только первые шаги его таблиц);\nlossy? — другой файл с потерями, качество не прочитано.\nq50 in q90, q60 in LL (lossless, без потерь): по пикселям видно прежнее\nсохранение в JPEG с качеством 50 или 60, оно и считается.\nWebP in LL: файл без потерь, сделанный из WebP с потерями (или AVIF),\nWebP? — если уверенности меньше. Это точно, если в картинке только\nцвета, возможные в WebP: тогда она считается файлом с потерями. Иначе это\nдогадка обученного детектора, неверная примерно для одной картинки из ста\n(WebP?) или из тысячи (WebP): такой WebP не помечается ни как худший,\nни как лучший. Качества ни то, ни другое не называет, часть пропускается.\nПовреждения JPEG можно потом частично убрать (столбец «Восст.»):\nкрасная пометка между двумя форматами — оценка, и ставится она, только когда\nразница велика; в остальных случаях сравнивайте сами картинки.\nПересохранённый JPEG сохраняет бóльшую часть прежних повреждений.\nq90 4:2:0\u2248q78 рядом с q88 4:4:4: два JPEG хранят цвет с разным\nразрешением (4:4:4 — полным, 4:2:2 — половинным, 4:2:0 — четвертным).\nПосле \u2248 — чем файл считается между ними. Для файла 4:2:0\nэто оценка по самому файлу: немного ниже его числа для фотографии,\nнамного ниже для маленькой картинки с резкими цветными краями.\nФайл 4:2:2 считается на 3 пункта ниже, пересохранённый файл 4:2:0 — на 6";

            s.ResultsListViewContextMenu_DeleteDefectItem_Text = "Удалить испорченные картинки в выделенных результатах";
            s.ResultsListViewContextMenu_DeleteFirstItem_Text = "Удалить первые картинки в выделенных результатах";
            s.ResultsListViewContextMenu_DeleteSecondItem_Text = "Удалить вторые картинки в выделенных результатах";
            s.ResultsListViewContextMenu_DeleteBothItem_Text = "Удалить все парные картинки в выделенных результатах";
            s.ResultsListViewContextMenu_RenameFirstToSecondIcon_ToolTip_Text = "Заместить вторые картинки первыми в выделенных результатах";
            s.ResultsListViewContextMenu_RenameSecondToFirstIcon_ToolTip_Text = "Заместить первые картинки вторыми в выделенных результатах";
            s.ResultsListViewContextMenu_RenameFirstLikeSecondButton_ToolTip_Text = "Переименовать первые картинки как вторые в выделенных результатах";
            s.ResultsListViewContextMenu_RenameSecondLikeFirstButton_ToolTipText = "Переименовать вторые картинки как первые в выделенных результатах";
            s.ResultsListViewContextMenu_MoveFirstToSecondButton_ToolTipText = "Переместить первые картинки ко вторым в выделенных результатах";
            s.ResultsListViewContextMenu_MoveSecondToFirstButton_ToolTipText = "Переместить вторые картинки к первыми в выделенных результатах";
            s.ResultsListViewContextMenu_MistakeItem_Text = "Пометить выделенные результаты как ошибочные";
            s.ResultsListViewContextMenu_PerformHintItem_Text = "Автоматически обработать выделенные результаты";

            s.MainStatusStrip_TotalLabel_Text = "Всего: ";
            s.MainStatusStrip_Shown_Format = "{0} из {1}";
            s.MainStatusStrip_CurrentLabel_Text = "Текущий: ";
            s.MainStatusStrip_SelectedLabel_Text = "Выделено: ";
            s.MainStatusStrip_ScaleMarksLabel_Text = "Метки масштаба: ";
            s.MainStatusStrip_PictureMarksLabel_Text = "Метки картинок: ";

            s.MainMenu_FileMenuItem_Text = "Файл";
            s.MainMenu_File_OpenProfileMenuItem_Text = "Открыть профиль поиска";
            s.MainMenu_File_SaveProfileAsMenuItem_Text = "Сохранить профиль поиска как";
            s.MainMenu_File_LoadProfileOnLoadingMenuItem_Text = "Загружать профиль при загрузке";
            s.MainMenu_File_SaveProfileOnClosingMenuItem_Text = "Сохранять профиль при закрытие";
            s.MainMenu_File_ExitMenuItem_Text = "Выход";

            s.MainMenu_EditMenuItem_Text = "Правка";
            s.MainMenu_Edit_UndoMenuItem_Text = "Отменить (Ctrl-Z)";
            s.MainMenu_Edit_RedoMenuItem_Text = "Повторить (Ctrl-Y)";
            s.MainMenu_Edit_SelectAllMenuItem_Text = "Выделить все (Ctrl-A)";

            s.MainMenu_ViewMenuItem_Text = "Вид";
            s.MainMenu_View_ToolMenuItem_Text = "Панель инструментов";
            s.MainMenu_View_StatusMenuItem_Text = "Строка состояния";
            s.MainMenu_View_SelectColumnsMenuItem_Text = "Выбор столбцов";
            s.MainMenu_View_HotKeysMenuItem_Text = "Горячие клавиши";
            s.MainMenu_View_StretchSmallImagesMenuItem_Text = "Растягивать небольшие изображения";
            s.MainMenu_View_ProportionalImageSizeMenuItem_Text = "Пропорциональный размер картинок";
            s.MainMenu_View_ResultCountsMenuItem_Text = "Статус на средней панели инструментов";
            s.MainMenu_View_AlignImagesToDividerMenuItem_Text = "Выровнять изображения по разделителю";
            s.ResultCountsPanel_ScaleMarksShort_Text = "Метки";

            s.ScaleMarks_Counts_Text = "Измерено {0:N0} пар из {1:N0}";
            s.PictureMarks_Counts_Text = "Прочитано {0:N0} картинок из {1:N0}";
            s.ScaleMarks_Left_Text = "осталось около {0}";
            s.ScaleMarks_UnderMinuteLeft_Text = "осталось меньше минуты";
            s.ScaleMarks_Hours_Text = "{0} ч {1} мин";
            s.ScaleMarks_HoursShort_Text = "{0:0.#} ч";
            s.ScaleMarks_Minutes_Text = "{0} мин";
            s.MainMenu_View_ShowNeighbourImageMenuItem_Text = "Показывать соседние изображения";
            s.MainMenu_View_ScaleMarksMenuItem_Text = "Отмечать увеличенные копии и их источники (\u25B2 \u25BC \u25CF ~)";
            s.MainMenu_View_OriginalMarksMenuItem_Text = "Отмечать неувеличенные картинки (o)";
            s.MainMenu_View_AiMarksMenuItem_Text = "Отмечать увеличенные нейросетью (AI, AI?)";
            s.MainMenu_View_AiMarksMenuItem_Missing_Text = "Нет файла нейросети: ai_upscale.onnx в папке {0}";

            s.MainMenu_SearchMenuItem_Text = "Поиск";
            s.MainMenu_Search_StartMenuItem_Text = "Начать поиск";
            s.MainMenu_Search_RefreshResultsMenuItem_Text = "Обновить результаты";
            s.MainMenu_Search_RefreshImagesMenuItem_Text = "Удалить неактуальные записи из базы данных о картинках";
            s.MainMenu_Search_PathsMenuItem_Text = "Пути";
            s.MainMenu_Search_OptionsMenuItem_Text = "Опции";
            s.MainMenu_Search_OnePathMenuItem_Text = "Один путь поиска";
            s.MainMenu_Search_UseImageDataBaseMenuItem_Text = "Использовать базу данных о картинках";
            s.MainMenu_Search_CheckResultsAtLoadingMenuItem_Text = "Проверять результаты при загрузке";
            s.MainMenu_Search_CheckMistakesAtLoadingMenuItem_Text = "Проверять базу данных об ошибках при загрузке";

            s.MainMenu_HelpMenuItem_Text = "Справка";
            s.MainMenu_Help_HelpMenuItem_Text = "Справка";
            s.MainMenu_Help_AboutProgramMenuItem_Text = "О программе...";
            s.MainMenu_Help_CheckingForUpdatesMenuItem_Text = "Проверять наличие обновлений";

            s.MainMenu_NewVersionMenuItem_Text = "Новая версия";
            s.MainMenu_NewVersionMenuItem_Tooltip = "AntiDupl.NET-{0} доступна на сайте!";

            s.SelectHotKeysForm_InvalidHotKeyToolTipText = "Эта комбинация клавиш уже используется для других целей.";
            
            s.LanguageMenuItem_Text = "Язык";

            s.ViewModeMenuItem_Text = "Режим просмотра результатов";
            s.ViewModeMenuItem_VerticalPairTableMenuItem_Text = "Таблица вертикальных пар";
            s.ViewModeMenuItem_HorizontalPairTableMenuItem_Text = "Таблица горизонтальных пар";
            s.ViewModeMenuItem_GroupedThumbnailsMenuItem_Text = "Сгруппированные миниатюры";

            s.ColorModeMenuItem_Text = "Тема";
            s.ColorModeMenuItem_SystemMenuItem_Text = "Как в Windows";
            s.ColorModeMenuItem_LightMenuItem_Text = "Светлая";
            s.ColorModeMenuItem_DarkMenuItem_Text = "Тёмная";
            s.ColorModeMenuItem_RestartMessage = "Тема изменится при следующем запуске программы.";

            s.ImagePreviewContextMenu_CopyPathItem_Text = "Скопировать путь";
            s.ImagePreviewContextMenu_CopyFileNameItem_Text = "Скопировать имя картинки";
            s.ImagePreviewContextMenu_OpenImageItem_Text = "Открыть картинку";
            s.ImagePreviewContextMenu_OpenFolderItem_Text = "Открыть каталог с картинкой";
            s.ImagePreviewContextMenu_AddToIgnore_Text = "Добавить в игнорируемые";
            s.ImagePreviewContextMenu_AddToIgnoreDirectory_Text = "Добавить директорию в игнорируемые";
            s.ImagePreviewContextMenu_RenameImageItem_Text = "Переименовать картинку";
            s.ImagePreviewContextMenu_RenameImageLikeNeighbour_Text = "Переименовать картинку как соседнию";
            s.ImagePreviewContextMenu_MoveImageToNeighbourItem_Text = "Переместить картинку к соседней";
            s.ImagePreviewContextMenu_MoveAndRenameImageToNeighbourItem_Text = "Переместить и переименовать к соседней";
            s.ImagePreviewContextMenu_MoveGroupToNeighbourItem_Text = "Перенести группу в папку к соседней";
            s.ImagePreviewContextMenu_RenameGroupAsNeighbourItem_Text = "Переименовать файлы в группе как соседней файл";

            s.ImagePreviewPanel_EXIF_Text = "EXIF";
            s.ImagePreviewPanel_EXIF_Tooltip_ImageDescription = "Описание: ";
            s.ImagePreviewPanel_EXIF_Tooltip_EquipMake = "Изготовитель камеры: ";
            s.ImagePreviewPanel_EXIF_Tooltip_EquipModel = "Модель камеры: ";
            s.ImagePreviewPanel_EXIF_Tooltip_SoftwareUsed = "Программное обеспечение: ";
            s.ImagePreviewPanel_EXIF_Tooltip_DateTime = "Дата/Время: ";
            s.ImagePreviewPanel_EXIF_Tooltip_Artist = "Автор: ";
            s.ImagePreviewPanel_EXIF_Tooltip_UserComment = "Комментарий: ";
        }

        static private Strings Create()
        {
            Strings strings = new Strings();
            CopyTo(strings);
            return strings;
        }

        static public Strings Get()
        {
            return m_strings;
        }

        static private Strings m_strings = Create();
    }
}
